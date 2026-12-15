package main

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"
)

func testConfig(upstream string, maxBodyBytes int64, concurrency int) config {
	target, err := url.Parse(upstream)
	if err != nil {
		panic(err)
	}
	return config{
		upstream:     target,
		allowedHosts: parseAllowedHosts("127.0.0.1,localhost,::1,ww.test"),
		maxBodyBytes: maxBodyBytes,
		concurrency:  concurrency,
	}
}

func TestProxyRemovesSpoofedForwardingAndRequestIDHeaders(t *testing.T) {
	type observed struct {
		ForwardedFor   string `json:"forwarded_for"`
		ForwardedHost  string `json:"forwarded_host"`
		ForwardedProto string `json:"forwarded_proto"`
		Forwarded      string `json:"forwarded"`
		RequestID      string `json:"request_id"`
		Host           string `json:"host"`
		Cookie         string `json:"cookie"`
		CSRF           string `json:"csrf"`
		Path           string `json:"path"`
	}
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewEncoder(w).Encode(observed{
			ForwardedFor:   r.Header.Get("X-Forwarded-For"),
			ForwardedHost:  r.Header.Get("X-Forwarded-Host"),
			ForwardedProto: r.Header.Get("X-Forwarded-Proto"),
			Forwarded:      r.Header.Get("Forwarded"),
			RequestID:      r.Header.Get("X-Request-ID"),
			Host:           r.Host,
			Cookie:         r.Header.Get("Cookie"),
			CSRF:           r.Header.Get("X-CSRF-Token"),
			Path:           r.URL.RequestURI(),
		})
	}))
	defer upstream.Close()

	gateway := httptest.NewServer(newHandler(testConfig(upstream.URL, defaultMaxBodyBytes, 4)))
	defer gateway.Close()
	request, err := http.NewRequest(http.MethodGet, gateway.URL+"/api/health?check=live", nil)
	if err != nil {
		t.Fatal(err)
	}
	request.Host = "ww.test"
	request.Header.Set("X-Forwarded-For", "198.51.100.77")
	request.Header.Set("X-Forwarded-Host", "attacker.invalid")
	request.Header.Set("X-Forwarded-Proto", "https")
	request.Header.Set("Forwarded", "for=198.51.100.77;host=attacker.invalid;proto=https")
	request.Header.Set("X-Request-ID", "caller-chosen")
	request.Header.Set("X-CSRF-Token", "csrf-token")
	request.AddCookie(&http.Cookie{Name: "trion_session", Value: "opaque-session"})
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		t.Fatalf("got status %d", response.StatusCode)
	}
	var got observed
	if err := json.NewDecoder(response.Body).Decode(&got); err != nil {
		t.Fatal(err)
	}
	if got.ForwardedFor != "127.0.0.1" {
		t.Errorf("spoofed client address reached upstream: %q", got.ForwardedFor)
	}
	if got.ForwardedHost != "ww.test" || got.ForwardedProto != "http" {
		t.Errorf("gateway did not set trusted forwarding headers: %+v", got)
	}
	if got.Forwarded != "" || got.RequestID == "" || got.RequestID == "caller-chosen" {
		t.Errorf("untrusted forwarding/request ID was preserved: %+v", got)
	}
	if got.Host != "ww.test" || got.Cookie != "trion_session=opaque-session" || got.CSRF != "csrf-token" {
		t.Errorf("same-origin browser headers were not preserved: %+v", got)
	}
	if got.Path != "/api/health?check=live" {
		t.Errorf("request path/query changed: %q", got.Path)
	}
}

func TestGatewayRejectsUnapprovedHost(t *testing.T) {
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusNoContent) }))
	defer upstream.Close()
	gateway := httptest.NewServer(newHandler(testConfig(upstream.URL, defaultMaxBodyBytes, 2)))
	defer gateway.Close()
	request, _ := http.NewRequest(http.MethodGet, gateway.URL, nil)
	request.Host = "attacker.invalid"
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusMisdirectedRequest {
		t.Fatalf("got status %d, want 421", response.StatusCode)
	}
}

func TestGatewayEnforcesRequestBodyLimit(t *testing.T) {
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.Copy(io.Discard, r.Body)
		w.WriteHeader(http.StatusNoContent)
	}))
	defer upstream.Close()
	gateway := httptest.NewServer(newHandler(testConfig(upstream.URL, 4, 2)))
	defer gateway.Close()
	response, err := http.Post(gateway.URL, "application/octet-stream", strings.NewReader("12345"))
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusRequestEntityTooLarge {
		t.Fatalf("got status %d, want 413", response.StatusCode)
	}
}

func TestGatewayReturnsRetryableCapacityResponse(t *testing.T) {
	entered := make(chan struct{}, 1)
	release := make(chan struct{})
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		entered <- struct{}{}
		<-release
		w.WriteHeader(http.StatusNoContent)
	}))
	defer upstream.Close()
	gateway := httptest.NewServer(newHandler(testConfig(upstream.URL, defaultMaxBodyBytes, 1)))
	defer gateway.Close()

	firstResult := make(chan error, 1)
	go func() {
		response, err := http.Get(gateway.URL)
		if err == nil {
			response.Body.Close()
		}
		firstResult <- err
	}()
	select {
	case <-entered:
	case <-time.After(3 * time.Second):
		t.Fatal("first request never reached upstream")
	}
	second, err := http.Get(gateway.URL)
	if err != nil {
		t.Fatal(err)
	}
	second.Body.Close()
	if second.StatusCode != http.StatusServiceUnavailable || second.Header.Get("Retry-After") != "2" {
		t.Fatalf("got status %d and Retry-After %q", second.StatusCode, second.Header.Get("Retry-After"))
	}
	close(release)
	if err := <-firstResult; err != nil {
		t.Fatal(err)
	}
}

func TestLoopbackUpstreamRejectsExternalOrigins(t *testing.T) {
	for _, raw := range []string{
		"https://127.0.0.1:8001",
		"http://example.com",
		"http://user:pass@127.0.0.1:8001",
		"http://127.0.0.1:8001/admin",
	} {
		if _, err := parseLoopbackUpstream(raw); err == nil {
			t.Errorf("accepted unsafe upstream %q", raw)
		}
	}
	if _, err := parseLoopbackUpstream(defaultUpstream); err != nil {
		t.Fatalf("rejected default loopback upstream: %v", err)
	}
}
