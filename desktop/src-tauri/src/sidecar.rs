//! Starts the Python core (`desktop/sidecar/fetchjav_api.py`) as a child
//! process and tells the UI where to reach it.
//!
//! The child prints `FETCHJAV_API_READY port=<n>` when it is listening on
//! 127.0.0.1. It exits on its own when its stdin closes, and we also kill it
//! when the app exits.

use std::collections::VecDeque;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use serde::Serialize;

const READY_PREFIX: &str = "FETCHJAV_API_READY port=";
const STDERR_TAIL: usize = 30;
/// How long the Python core gets to save the download queue on exit.
const SHUTDOWN_GRACE: Duration = Duration::from_secs(5);

#[derive(Clone, Serialize)]
#[serde(tag = "state", rename_all = "lowercase")]
pub enum Status {
    Starting,
    Ready { base_url: String, token: String },
    Failed { message: String },
}

pub struct Sidecar {
    status: Mutex<Status>,
    child: Mutex<Option<Child>>,
}

impl Sidecar {
    pub fn new() -> Arc<Self> {
        Arc::new(Self {
            status: Mutex::new(Status::Starting),
            child: Mutex::new(None),
        })
    }

    pub fn status(&self) -> Status {
        self.status.lock().unwrap().clone()
    }

    fn set_status(&self, status: Status) {
        *self.status.lock().unwrap() = status;
    }

    /// Spawns the Python core; returns at once, readiness arrives later.
    /// `bundled` is the installed app's `fetchjav-core.exe` (PyInstaller);
    /// without it the core runs from the source tree.
    pub fn start(self: &Arc<Self>, bundled: Option<PathBuf>) {
        let token = match new_token() {
            Ok(t) => t,
            Err(e) => return self.set_status(Status::Failed { message: e }),
        };

        let (mut cmd, program) = match bundled.filter(|p| p.is_file()) {
            Some(exe) => {
                let mut cmd = Command::new(&exe);
                if let Some(dir) = exe.parent() {
                    cmd.current_dir(dir);
                }
                (cmd, exe)
            }
            None => {
                let python = python_executable();
                let mut cmd = Command::new(&python);
                cmd.arg("-u")
                    .arg(sidecar_dir().join("fetchjav_api.py"))
                    // Same working folder as running main.py from source, so
                    // the default "download" folder is the one the old app uses.
                    .current_dir(repo_root());
                (cmd, python)
            }
        };
        cmd.env("FETCHJAV_API_TOKEN", &token)
            .env("PYTHONIOENCODING", "utf-8")
            .env("FETCHJAV_DESKTOP_VERSION", env!("CARGO_PKG_VERSION"))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }

        let mut child = match cmd.spawn() {
            Ok(c) => c,
            Err(e) => {
                return self.set_status(Status::Failed {
                    message: format!("could not start {}: {e}", program.display()),
                });
            }
        };
        let stdout = child.stdout.take().expect("stdout is piped");
        let stderr = child.stderr.take().expect("stderr is piped");
        *self.child.lock().unwrap() = Some(child);

        let tail = Arc::new(Mutex::new(VecDeque::with_capacity(STDERR_TAIL)));
        {
            let tail = Arc::clone(&tail);
            std::thread::spawn(move || {
                for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                    eprintln!("[python] {line}");
                    let mut t = tail.lock().unwrap();
                    if t.len() == STDERR_TAIL {
                        t.pop_front();
                    }
                    t.push_back(line);
                }
            });
        }

        let me = Arc::clone(self);
        std::thread::spawn(move || {
            let mut ready = false;
            for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                if !ready {
                    if let Some(port) = line.strip_prefix(READY_PREFIX) {
                        ready = true;
                        me.set_status(Status::Ready {
                            base_url: format!("http://127.0.0.1:{}", port.trim()),
                            token: token.clone(),
                        });
                        continue;
                    }
                }
                println!("[python] {line}");
            }
            // stdout closed: the process is gone (or about to be).
            std::thread::sleep(Duration::from_millis(200));
            let log = tail
                .lock()
                .unwrap()
                .iter()
                .cloned()
                .collect::<Vec<_>>()
                .join("\n");
            me.set_status(Status::Failed {
                message: if log.is_empty() {
                    "the Python core exited".into()
                } else {
                    format!("the Python core exited:\n{log}")
                },
            });
        });
    }

    /// Closes the child's stdin so it can mark running downloads for resume
    /// and save the queue, then kills it if it has not exited in time.
    pub fn stop(&self) {
        let Some(mut child) = self.child.lock().unwrap().take() else {
            return;
        };
        drop(child.stdin.take());
        let deadline = Instant::now() + SHUTDOWN_GRACE;
        while Instant::now() < deadline {
            match child.try_wait() {
                Ok(Some(_)) => return,
                Ok(None) => std::thread::sleep(Duration::from_millis(50)),
                Err(_) => break,
            }
        }
        let _ = child.kill();
        let _ = child.wait();
    }
}

fn new_token() -> Result<String, String> {
    let mut buf = [0u8; 24];
    getrandom::fill(&mut buf).map_err(|e| format!("no randomness for the API token: {e}"))?;
    Ok(buf.iter().map(|b| format!("{b:02x}")).collect())
}

/// `desktop/sidecar`, next to this crate: the core's sources, used when the
/// app runs without a bundled `fetchjav-core.exe` (development).
fn sidecar_dir() -> PathBuf {
    // parent() instead of "..": Python's venv check rejects paths with "..".
    let manifest = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    manifest.parent().unwrap_or(&manifest).join("sidecar")
}

/// The repository root (two levels above this crate).
fn repo_root() -> PathBuf {
    let dir = sidecar_dir();
    dir.parent()
        .and_then(|p| p.parent())
        .map(PathBuf::from)
        .unwrap_or(dir)
}

/// `FETCHJAV_PYTHON`, else the sidecar's own venv, else `python` on PATH.
fn python_executable() -> PathBuf {
    if let Some(p) = std::env::var_os("FETCHJAV_PYTHON") {
        return PathBuf::from(p);
    }
    let venv = sidecar_dir().join(".venv");
    let candidate = if cfg!(windows) {
        venv.join("Scripts").join("python.exe")
    } else {
        venv.join("bin").join("python")
    };
    if candidate.is_file() {
        return candidate;
    }
    PathBuf::from(if cfg!(windows) { "python" } else { "python3" })
}
