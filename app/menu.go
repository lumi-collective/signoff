package main

import "github.com/wailsapp/wails/v3/pkg/application"

// appMenu is Wails' default menu without its Help, whose one item opens wails.io in the current window and panics
// when there is none (after Cmd+W the window is only hidden). Window > Signoff brings the window back.
func (s *appShell) appMenu() *application.Menu {
	m := application.NewMenu()
	m.AddRole(application.AppMenu)
	m.AddRole(application.FileMenu)
	m.AddRole(application.EditMenu)
	m.AddRole(application.ViewMenu)
	// The role makes it NSApp's windows menu, which lists the open windows.
	m.AddRole(application.WindowMenu)
	// Cmd+0 is Window > Signoff's, as in Apple's own apps; Actual Size stays on a click.
	m.FindByRole(application.ResetZoom).RemoveAccelerator()
	w := m.FindByRole(application.WindowMenu).GetSubmenu()
	w.AddSeparator()
	// Wails runs each menu click in a goroutine of its own; the go only keeps the tray's pattern.
	w.Add("Signoff").SetAccelerator("CmdOrCtrl+0").OnClick(func(*application.Context) { go s.show() })
	return m
}

// about is the text under the app's name in About Signoff.
func about(version string) string {
	if version == "" {
		return ""
	}
	return "Version " + version
}
