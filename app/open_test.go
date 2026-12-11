package main

import (
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"
)

const fakeLink = "http://127.0.0.1:5/b/abcdefghijklmnop/"

// holdLock takes inbox.lock as a running inbox does.
func holdLock(t *testing.T, home string) {
	t.Helper()
	write(t, filepath.Join(home, "inbox.lock"), "")
	fd, err := syscall.Open(filepath.Join(home, "inbox.lock"), syscall.O_RDWR, 0)
	if err != nil {
		t.Fatal(err)
	}
	if err := syscall.Flock(fd, syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { syscall.Close(fd) })
}

// A live inbox answers the control socket, so the open does not first look at the lock (three looks, 100 ms of
// sleep): the fake launcher would fail the start, and the held lock would cost the sleep.
func TestOpenInboxAsksBeforeItLooksAtTheLock(t *testing.T) {
	home := shortDir(t)
	holdLock(t, home)
	write(t, filepath.Join(home, "inbox.json"), `{"schema": 1, "port": 5}`)
	fakeControl(t, home, "{\"link\": \""+fakeLink+"\"}\n", nil)
	began := time.Now()
	link, port, err := openInbox("/nonexistent/signoff", home)
	if err != nil || link != fakeLink || port != 5 {
		t.Fatalf("link %q, port %d, err %v", link, port, err)
	}
	if took := time.Since(began); took > 50*time.Millisecond {
		t.Fatalf("took %v", took)
	}
}

// With no inbox the old way runs: the lock look, then the start (which fails here, there is no launcher).
func TestOpenInboxStartsWhenNoInboxAnswers(t *testing.T) {
	home := shortDir(t)
	_, _, err := openInbox("/nonexistent/signoff", home)
	if err == nil || !strings.Contains(err.Error(), "cannot start the inbox") {
		t.Fatalf("err %v", err)
	}
}

// A socket that answers while inbox.json is not whole yet (an inbox restarting) is asked again, as before.
func TestOpenInboxAsksAgainOnAHalfWrittenFile(t *testing.T) {
	home := shortDir(t)
	holdLock(t, home)
	write(t, filepath.Join(home, "inbox.json"), `{"schema": 1, "po`)
	fakeControl(t, home, "{\"link\": \""+fakeLink+"\"}\n", nil)
	go func() {
		time.Sleep(300 * time.Millisecond)
		write(t, filepath.Join(home, "inbox.json"), `{"schema": 1, "port": 5}`)
	}()
	link, _, err := openInbox("/nonexistent/signoff", home)
	if err != nil || link != fakeLink {
		t.Fatalf("link %q, err %v", link, err)
	}
}
