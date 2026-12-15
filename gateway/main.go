package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log/slog"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"
)

const (
	defaultListenAddress = "127.0.0.1:8000"
	defaultUpstream      = "http://127.0.0.1:8001"
	defaultAllowedHosts  = "127.0.0.1,localhost,::1"
	defaultMaxBodyBytes  = int64(22 << 20)
	defaultConcurrency   = 256
)

type config struct {
	listenAddress string
	upstream      *url.URL
	allowedHosts  map[string]struct{}
	maxBodyBytes  int64
	concurrency   int
	logger        *slog.Logger
}

func main() {
	if err := run(); err != nil {
		slog.Error("gateway stopped", "error", err)
		os.Exit(1)
	}
}

func run() error {
	listen := flag.String("listen", envOr("TRION_GATEWAY_LISTEN", defaultListenAddress), "gateway listen address")
	upstreamText := flag.String("upstream", envOr("TRION_GATEWAY_UPSTREAM", defaultUpstream), "loopback FastAPI upstream")
	allowedHostsText := flag.String("allowed-hosts", envOr("TRION_GATEWAY_ALLOWED_HOSTS", defaultAllowedHosts), "comma-separated accepted HTTP Host names")
	maxBodyBytes := flag.Int64("max-body-bytes", defaultMaxBodyBytes, "maximum proxied request body size")
	concurrency := flag.Int("max-concurrency", defaultConcurrency, "maximum simultaneous proxied requests")
	flag.Parse()

	upstream, err := parseLoopbackUpstream(*upstreamText)
	if err != nil {
		return err
	}
	allowedHosts := parseAllowedHosts(*allowedHostsText)
	if len(allowedHosts) == 0 {
		return errors.New("at least one allowed host is required")
	}
	if *maxBodyBytes <= 0 || *concurrency <= 0 {
		return errors.New("body and concurrency limits must be positive")
	}

	logger := slog.New(slog.NewJSONHandler(os.Stderr, &slog.HandlerOptions{Level: slog.LevelInfo}))
	settings := config{
		listenAddress: *listen,
		upstream:      upstream,
		allowedHosts:  allowedHosts,
		maxBodyBytes:  *maxBodyBytes,
		concurrency:   *concurrency,
		logger:        logger,
	}
	server := &http.Server{
		Addr:              settings.listenAddress,
		Handler:           newHandler(settings),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       2 * time.Minute,
		WriteTimeout:      5 * time.Minute,
		IdleTimeout:       90 * time.Second,
		MaxHeaderBytes:    16 << 10,
	}

	listener, err := net.Listen("tcp", server.Addr)
	if err != nil {
		return fmt.Errorf("listen on %s: %w", server.Addr, err)
	}
	logger.Info("Witness World Go gateway listening", "address", server.Addr, "upstream", upstream.Host)

	serveResult := make(chan error, 1)
	go func() { serveResult <- server.Serve(listener) }()

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	select {
	case err := <-serveResult:
		if errors.Is(err, http.ErrServerClosed) {
			return nil
		}
		return err
	case <-ctx.Done():
		shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		defer cancel()
		return server.Shutdown(shutdownCtx)
	}
}

func parseLoopbackUpstream(raw string) (*url.URL, error) {
	parsed, err := url.Parse(raw)
	if err != nil || parsed.Scheme != "http" || parsed.Hostname() == "" || parsed.User != nil || parsed.RawQuery != "" || parsed.Fragment != "" || (parsed.Path != "" && parsed.Path != "/") {
		return nil, errors.New("upstream must be a plain HTTP origin without credentials, path, query, or fragment")
	}
	host := strings.ToLower(strings.Trim(parsed.Hostname(), "[]"))
	if host != "localhost" {
		ip := net.ParseIP(host)
		if ip == nil || !ip.IsLoopback() {
			return nil, errors.New("upstream must resolve to a loopback address")
		}
	}
	parsed.Path = ""
	return parsed, nil
}

func parseAllowedHosts(raw string) map[string]struct{} {
	hosts := make(map[string]struct{})
	for _, value := range strings.Split(raw, ",") {
		host := normalizeHost(strings.TrimSpace(value))
		if host != "" {
			hosts[host] = struct{}{}
		}
	}
	return hosts
}

func normalizeHost(value string) string {
	value = strings.TrimSpace(strings.ToLower(value))
	if host, _, err := net.SplitHostPort(value); err == nil {
		value = host
	}
	return strings.Trim(value, "[]")
}

func envOr(name, fallback string) string {
	if value := strings.TrimSpace(os.Getenv(name)); value != "" {
		return value
	}
	return fallback
}
