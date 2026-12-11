#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod jobs;
mod media;
mod processing;
mod review_media;
mod export_actions;
mod runtime;
mod runtime_resources;
mod worker;

use std::sync::Arc;
use tauri::Manager;

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(media::MediaSelection::default())
        .manage(Arc::new(jobs::Supervisor::default()))
        .register_asynchronous_uri_scheme_protocol("review-media", |context, request, responder| {
            let app = context.app_handle().clone();
            let label = context.webview_label().to_owned();
            tauri::async_runtime::spawn_blocking(move || {
                review_media::handle(app, label, request, responder)
            });
        })
        .invoke_handler(tauri::generate_handler![
            runtime::get_runtime_info,
            review_media::authorize_review_media,
            export_actions::export_file_action,
            worker::check_python_worker,
            jobs::start_diagnostic_job,
            jobs::get_job_state,
            jobs::cancel_diagnostic_job,
            jobs::start_processing_job,
            media::select_source_video,
            media::select_output_workspace,
            media::get_media_selection
        ])
        // Opt-in read-only measurements for native/DPI investigations; no resize corrections.
        .on_window_event(|window, event| {
            if cfg!(debug_assertions)
                && std::env::var_os("CONTENT_PIPELINE_WINDOW_DIAGNOSTICS").is_some()
                && matches!(event, tauri::WindowEvent::Resized(_) | tauri::WindowEvent::ScaleFactorChanged { .. } | tauri::WindowEvent::Focused(true))
            {
                let view = window.get_webview_window(window.label());
                eprintln!("WINDOW_BOUNDS event={event:?} outer={:?} client={:?} scale={:?} webview={:?}",
                    window.outer_size(), window.inner_size(), window.scale_factor(),
                    view.map(|v| v.as_ref().bounds()));
            }
        })
        .build(tauri::generate_context!())
        .expect("failed to build Content Pipeline")
        .run(|app, event| {
            if let tauri::RunEvent::ExitRequested { api, .. } = event {
                let supervisor = app.state::<Arc<jobs::Supervisor>>().inner().clone();
                if supervisor.shutdown() {
                    api.prevent_exit();
                    let app = app.clone();
                    tauri::async_runtime::spawn_blocking(move || {
                        supervisor.wait_stopped();
                        app.exit(0);
                    });
                }
            }
        });
}
