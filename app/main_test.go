package main

import (
	"os"
	"strings"
	"testing"
)

// The page turns into its phone layout at 760 CSS px and below: the window never gets that narrow.
func TestWindowKeepsTheDesktopLayout(t *testing.T) {
	o := windowOptions("x")
	if o.MinWidth <= 760 || o.MinHeight < 500 {
		t.Errorf("window minimum is %dx%d, want wider than 760 and at least 500 high", o.MinWidth, o.MinHeight)
	}
	// Every place the page switches to the phone layout: one moved above the window's minimum fails here.
	for _, c := range []struct {
		file, rule string
		n          int
	}{
		{"page.css", "@media (max-width:760px)", 3},               // the layout's two, and the Zoom reader filling the screen
		{"page-inbox.js", "matchMedia('(max-width: 760px)')", 1},  // the open row as a bottom sheet
		{"page-rounds.js", "matchMedia('(max-width: 760px)')", 1}, // a round's page opens in Focus
	} {
		src, err := os.ReadFile("../plugin/signoff/" + c.file)
		if err != nil {
			t.Fatal(err)
		}
		if got := strings.Count(string(src), c.rule); got != c.n {
			t.Errorf("%s has %s %d times, want %d: the window's minimum follows that breakpoint", c.file, c.rule, got, c.n)
		}
	}
}

// Tab stops on the page's links (a round's row) and buttons (Park, Back), as in Chrome: WKWebView, like Safari,
// skips them unless told.
func TestTabReachesLinks(t *testing.T) {
	o := windowOptions("x")
	if p := &o.Mac.WebviewPreferences.TabFocusesLinks; !p.IsSet() || !p.Get() {
		t.Error("the window's webview does not set TabFocusesLinks")
	}
}

func TestWindowStaysOnlyOnItsOwnLiveInbox(t *testing.T) {
	cases := []struct {
		name                         string
		win, hidden                  bool
		alive                        bool
		server, loaded               string
		want, aliveAsked, serverRead bool
	}{
		{"same live inbox", true, false, true, "a1", "a1", true, true, true},
		{"hidden window", true, true, true, "a1", "a1", false, false, false},
		{"no window", false, false, true, "a1", "a1", false, false, false},
		{"inbox dead", true, false, false, "a1", "a1", false, true, false},
		{"another server_id", true, false, true, "b2", "a1", false, true, true},
		{"inbox.json unreadable", true, false, true, "", "a1", false, true, true},
	}
	for _, c := range cases {
		asked, read := false, false
		alive := func() bool { asked = true; return c.alive }
		server := func() string { read = true; return c.server }
		got := windowStays(c.win, c.hidden, alive, server, c.loaded)
		if got != c.want || asked != c.aliveAsked || read != c.serverRead {
			t.Errorf("%s: windowStays = %v (alive asked %v, server read %v), want %v (%v, %v)",
				c.name, got, asked, read, c.want, c.aliveAsked, c.serverRead)
		}
	}
	if id := inboxServer(t.TempDir()); id != "" { // no inbox.json: never equal to a page's inbox
		t.Errorf("no inbox.json gave %q", id)
	}
}
