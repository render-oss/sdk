package render

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"strconv"
	"time"
)

// APIError is a failed API response. Match it with errors.As to read the
// HTTP status and the error code the API sent, if any. An APIError for a code
// the SDK knows also matches that code's sentinel error with errors.Is, like
// ErrSandboxGroupSuspended.
type APIError struct {
	StatusCode int
	Code       string
	Message    string
	// RequestID identifies the request for Render support. It's empty when
	// the response didn't carry one.
	RequestID string
	// RetryAfter is how long the API asked you to wait before retrying, from
	// the Retry-After header. It's zero when the response didn't send one.
	RetryAfter time.Duration
	// RateLimit is your rate limit as of this response, or nil when the
	// response didn't report one.
	RateLimit *RateLimit

	sentinel error
	text     string
}

// RateLimit is a rate limit as the API reported it in the RateLimit-* headers.
type RateLimit struct {
	// Limit is how many requests the window allows.
	Limit int
	// Remaining is how many requests are left in the window.
	Remaining int
	// Reset is how long until the window resets.
	Reset time.Duration
}

func (e *APIError) Error() string { return e.text }

func (e *APIError) Unwrap() error { return e.sentinel }

// withSentinel makes e match sentinel with errors.Is and leads its message with it.
func (e *APIError) withSentinel(sentinel error, subject string) *APIError {
	e.sentinel = sentinel
	e.text = fmt.Sprintf("%v: %s", sentinel, subject)
	return e
}

// errorBody pulls code and message out of an API error body, if it has them.
func errorBody(body []byte) (code, message string) {
	var e struct{ Code, Message string }
	_ = json.Unmarshal(body, &e)
	return e.Code, e.Message
}

func apiError(op string, resp *http.Response, body []byte) *APIError {
	code, message := errorBody(body)
	text := fmt.Sprintf("%s failed with status %d", op, resp.StatusCode)
	if trimmed := bytes.TrimSpace(body); len(trimmed) > 0 {
		text += ": " + string(trimmed)
	}
	return &APIError{
		StatusCode: resp.StatusCode,
		Code:       code,
		Message:    message,
		RequestID:  requestID(resp.Header),
		RetryAfter: retryAfter(resp.Header.Get("Retry-After")),
		RateLimit:  rateLimit(resp.Header),
		text:       text,
	}
}

// retryAfter is the delay a Retry-After header asks for. The header is either
// a number of seconds or an HTTP date to wait until.
func retryAfter(value string) time.Duration {
	if seconds, err := strconv.Atoi(value); err == nil {
		return time.Duration(seconds) * time.Second
	}
	if retryAt, err := http.ParseTime(value); err == nil {
		return max(0, time.Until(retryAt).Truncate(time.Second))
	}
	return 0
}

// notFoundError is an APIError for a 404 whose message names what is missing.
func notFoundError(sentinel error, subject string, resp *http.Response, body []byte) *APIError {
	return apiError("", resp, body).withSentinel(sentinel, subject)
}

// requestID is the API's request ID, or the edge proxy's for calls to a
// sandbox, which don't pass through the API.
func requestID(h http.Header) string {
	if id := h.Get("render-request-id"); id != "" {
		return id
	}
	return h.Get("Rndr-ID")
}

// rateLimit reads the RateLimit-* headers, or returns nil when the response
// didn't report a rate limit. The API sends all three together, so one
// stands for all.
func rateLimit(h http.Header) *RateLimit {
	if h.Get("RateLimit-Limit") == "" {
		return nil
	}
	limit, _ := strconv.Atoi(h.Get("RateLimit-Limit"))
	remaining, _ := strconv.Atoi(h.Get("RateLimit-Remaining"))
	reset, _ := strconv.Atoi(h.Get("RateLimit-Reset"))
	return &RateLimit{Limit: limit, Remaining: remaining, Reset: time.Duration(reset) * time.Second}
}
