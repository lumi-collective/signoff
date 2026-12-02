package main

import (
	"os"
	"strings"
	"testing"
)

// WebKit's link preview (a Force Click on a link) shows the live page in a webview of its own, and a click on it
// opens the URL, page token included, in the default browser: past the navigation policy. The policy turns it off
// on the webview before any page loads in it. A Go test makes no WKWebView, so it reads the source; the app's run
// shows the effect.
func TestPolicyTurnsLinkPreviewOff(t *testing.T) {
	src, err := os.ReadFile("nav_darwin.m")
	if err != nil {
		t.Fatal(err)
	}
	_, body, ok := strings.Cut(string(src), "static void decidePolicy(")
	body, _, _ = strings.Cut(body, "\n}\n")
	// A line by line look, so a commented-out line does not pass.
	found := false
	for _, line := range strings.Split(body, "\n") {
		if strings.TrimSpace(line) == "webView.allowsLinkPreview = NO;" {
			found = true
		}
	}
	if !ok || !found {
		t.Error("decidePolicy does not set allowsLinkPreview to NO")
	}
}

// TestNavigationPolicyInstalls fails when Wails renames its webview delegate, grows its own navigation policy or
// new-window handler (either variant), or drops its wails:// handler: the app's policy would not run, or its
// scheme would stay open, and the app refuses to open a window. Not covered: that Wails still makes this class the
// webview's navigation and UI delegate (webview_window_darwin.go, windowNew); the app's run shows that.
func TestNavigationPolicyInstalls(t *testing.T) {
	if !installNav() || !installNav() {
		t.Fatal("the navigation policy could not be added to Wails' webview delegate")
	}
	if navAllowC() != navAllow {
		t.Fatalf("nav_darwin.h says %d is allow, nav.go %d", navAllowC(), navAllow)
	}
}
