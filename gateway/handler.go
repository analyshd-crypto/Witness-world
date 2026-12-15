package main

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net"
	"net/http"
	"net/http/httputil"
	"time"
)

func newHandler(settings config) http.Handler {
	transport := &http.Transport{
		Proxy:                 nil,
		DialContext:           (&net.Dialer{Timeout: 3 * time.Second, KeepAlive: 30 * time.Second}).DialContext,
		ForceAttemptHTTP2:     false,
		MaxIdleConns:          128,
		MaxIdleConnsPerHost:   128,
		MaxConnsPerHost:       settings.concurrency,
		IdleConnTimeout:       90 * time.Second,
		TLSHandshakeTimeout:   5 * time.Second,
		ResponseHeaderTimeout: 2 * time.Minute,
		ExpectContinueTimeout: time.Second,
	}
	proxy := &httputil.ReverseProxy{
		Transport: transport,
		Rewrite: func(request *httputil.ProxyRequest) {
			request.SetURL(settings.upstream)
			request.Out.Host = request.In.Host
			request.SetXForwarded()
		},
		FlushInterval: -1,
		ErrorHandler: func(w http.ResponseWriter, _ *http.Request, err error) {
			var tooLarge *http.MaxBytesError
			if errors.As(err, &tooLarge) {
				writeProblem(w, http.StatusRequestEntityTooLarge, "The request body exceeds the gateway limit.")
				return
			}
			if settings.logger != nil {
				settings.logger.Error("gateway upstream request failed", "error", err)
			}
			writeProblem(w, http.StatusBadGateway, "The application service is temporarily unavailable.")
		},
	}
	capacity := make(chan struct{}, settings.concurrency)

	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if _, ok := settings.allowedHosts[normalizeHost(r.Host)]; !ok {
			writeProblem(w, http.StatusMisdirectedRequest, "This host is not served by Witness World.")
			return
		}
		select {
		case capacity <- struct{}{}:
			defer func() { <-capacity }()
		default:
			w.Header().Set("Retry-After", "2")
			writeProblem(w, http.StatusServiceUnavailable, "The application is at request capacity; retry shortly.")
			return
		}

		if r.Body != nil {
			r.Body = http.MaxBytesReader(w, r.Body, settings.maxBodyBytes)
		}
		r.Header.Del("X-Request-ID")
		if requestID := randomRequestID(); requestID != "" {
			r.Header.Set("X-Request-ID", requestID)
		}
		proxy.ServeHTTP(w, r)
	})
}

func randomRequestID() string {
	var value [16]byte
	if _, err := rand.Read(value[:]); err != nil {
		return ""
	}
	return hex.EncodeToString(value[:])
}

func writeProblem(w http.ResponseWriter, status int, detail string) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]string{"detail": detail})
}
