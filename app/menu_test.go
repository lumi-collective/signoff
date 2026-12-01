package main

import (
	"go/ast"
	"log/slog"
	"net/http"
	"os"
	"strings"
	"sync"
	"testing"

	"github.com/wailsapp/wails/v3/pkg/application"
)

var testAppOnce sync.Once

// testShell gives a shell with an app, as main makes it. Wails keeps one app per process, so it is made once.
func testShell() *appShell {
	testAppOnce.Do(func() {
		application.New(application.Options{
			Name:   "Signoff",
			Logger: slog.New(slog.DiscardHandler),
			Assets: application.AssetOptions{Handler: http.NotFoundHandler(), DisableLogging: true},
		})
	})
	return &appShell{app: application.Get()}
}

// walkMenu calls f with each item that is no separator and its path of labels, submenus included.
func walkMenu(m *application.Menu, path string, f func(it *application.MenuItem, path string)) {
	for i := 0; m.ItemAt(i) != nil; i++ {
		it := m.ItemAt(i)
		if it.IsSeparator() {
			continue
		}
		p := path + " > " + it.Label()
		f(it, p)
		if it.IsSubmenu() {
			walkMenu(it.GetSubmenu(), p, f)
		}
	}
}

// Wails' own Help menu opens wails.io in the current window, and panics with none (after Cmd+W it is hidden).
// Each shortcut is on one item: NSMenu would take the first and the other would never run.
func TestAppMenuHasNoWailsHelp(t *testing.T) {
	m := testShell().appMenu()
	cmd0 := application.NewMenuItem("x").SetAccelerator("CmdOrCtrl+0").GetAccelerator()
	keys := map[string]string{}
	signoff := false
	walkMenu(m, "", func(it *application.MenuItem, p string) {
		if it.Label() == "Learn More" || p == " > Help" {
			t.Errorf("menu has %s", p)
		}
		a := it.GetAccelerator()
		if a == "" {
			return
		}
		if prev, ok := keys[a]; ok {
			t.Errorf("shortcut %s is on both %s and %s", a, prev, p)
		}
		keys[a] = p
		if p == " > Window > Signoff" && a == cmd0 {
			signoff = true
		}
	})
	if !signoff {
		t.Errorf("no Window > Signoff with %s", cmd0)
	}
	if w := m.FindByRole(application.WindowMenu); w == nil {
		t.Error("no Window menu role: macOS would not list the windows")
	}
	// Actual Size stays, on a click; zoom in and out keep their shortcuts.
	if m.FindByRole(application.ResetZoom) == nil {
		t.Error("no View > Actual Size")
	}
	for _, r := range []application.Role{application.ZoomIn, application.ZoomOut} {
		if it := m.FindByRole(r); it == nil || it.GetAccelerator() == "" {
			t.Errorf("zoom role %d has no shortcut", r)
		}
	}
}

// Window > Signoff brings the window up, as Open Signoff and a Dock click do.
func TestWindowMenuShowsTheWindow(t *testing.T) {
	found := 0
	for name, f := range appSource(t, false) {
		ast.Inspect(f, func(n ast.Node) bool {
			call, ok := n.(*ast.CallExpr)
			if !ok {
				return true
			}
			sel, ok := call.Fun.(*ast.SelectorExpr)
			if !ok || sel.Sel.Name != "OnClick" || !addsItem(sel.X, `"Signoff"`) {
				return true
			}
			found++
			shows := false
			ast.Inspect(call, func(n ast.Node) bool {
				if s, ok := n.(*ast.SelectorExpr); ok && s.Sel.Name == "show" {
					shows = true
				}
				return true
			})
			if !shows {
				t.Errorf("%s: the Signoff item's OnClick does not call show", name)
			}
			return true
		})
	}
	if found != 1 {
		t.Errorf("found %d OnClick handlers on a Signoff item, want 1", found)
	}
}

// addsItem says whether a chain of calls (x.Add("…").SetAccelerator(…)) starts with Add of that label.
func addsItem(e ast.Expr, label string) bool {
	for {
		call, ok := e.(*ast.CallExpr)
		if !ok {
			return false
		}
		sel, ok := call.Fun.(*ast.SelectorExpr)
		if !ok {
			return false
		}
		if sel.Sel.Name == "Add" && len(call.Args) == 1 {
			lit, ok := call.Args[0].(*ast.BasicLit)
			return ok && lit.Value == label
		}
		e = sel.X
	}
}

// main sets the app's menu: else appMenu would be built for nothing and Wails' default, Help and all, would stay.
func TestAppMenuIsSet(t *testing.T) {
	sets := 0
	for _, f := range appSource(t, false) {
		for _, d := range f.Decls {
			fn, ok := d.(*ast.FuncDecl)
			if !ok || fn.Name.Name != "main" || fn.Recv != nil {
				continue
			}
			ast.Inspect(fn.Body, func(n ast.Node) bool {
				call, ok := n.(*ast.CallExpr)
				if !ok {
					return true
				}
				sel, ok := call.Fun.(*ast.SelectorExpr)
				if !ok || sel.Sel.Name != "Set" {
					return true
				}
				if x, ok := sel.X.(*ast.SelectorExpr); !ok || x.Sel.Name != "Menu" {
					return true
				}
				if len(call.Args) == 1 {
					if arg, ok := call.Args[0].(*ast.CallExpr); ok {
						if s, ok := arg.Fun.(*ast.SelectorExpr); ok && s.Sel.Name == "appMenu" {
							sets++
						}
					}
				}
				return true
			})
		}
	}
	if sets != 1 {
		t.Errorf("main sets appMenu() as the menu %d times, want 1", sets)
	}
}

// About Signoff shows the version build.sh puts in; a bare go build has none and says nothing.
func TestAboutNamesTheVersion(t *testing.T) {
	if got := about("0.6.0"); got != "Version 0.6.0" {
		t.Errorf("about(0.6.0) = %q", got)
	}
	if got := about(""); got != "" {
		t.Errorf("about() = %q, want nothing", got)
	}
	src, err := os.ReadFile("build.sh")
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(src), "-X 'main.version=$version'") {
		t.Error("build.sh does not set main.version")
	}
}
