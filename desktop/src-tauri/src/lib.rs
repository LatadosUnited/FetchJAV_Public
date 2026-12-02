mod sidecar;

use std::sync::Arc;

use sidecar::{Sidecar, Status};
use tauri::{Manager, RunEvent};

/// Where the UI can reach the Python core, or why it cannot yet.
#[tauri::command]
fn api_status(sidecar: tauri::State<'_, Arc<Sidecar>>) -> Status {
    sidecar.status()
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let sidecar = Sidecar::new();

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .manage(Arc::clone(&sidecar))
        .invoke_handler(tauri::generate_handler![api_status])
        .setup(|app| {
            // Installed app: resources/core/fetchjav-core(.exe), see tauri.conf.json.
            // Debug builds always run the core from source: `tauri dev` also
            // copies the resources into target/debug, and that copy is
            // whatever was last packaged, not the code being edited.
            let bundled = if cfg!(debug_assertions) {
                None
            } else {
                app.path().resource_dir().ok().map(|dir| {
                    dir.join("core")
                        .join(format!("fetchjav-core{}", std::env::consts::EXE_SUFFIX))
                })
            };
            app.state::<Arc<Sidecar>>().start(bundled);
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application");

    app.run(move |_app, event| {
        if let RunEvent::Exit = event {
            sidecar.stop();
        }
    });
}
