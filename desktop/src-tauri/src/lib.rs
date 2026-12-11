use rand::RngCore;
use serde::Serialize;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Manager, RunEvent};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x08000000;

#[derive(Serialize, Clone)]
#[serde(rename_all = "camelCase")]
pub struct LocalBackendInfo {
    pub base_url: String,
    pub port: u16,
    pub data_dir: String,
    pub status: String,
    pub access_key: String,
}

struct BackendState {
    child: Option<Child>,
    port: u16,
    handshake: String,
    access_key: String,
    #[cfg(windows)]
    job_handle: isize,
}

struct ManagedBackend(Mutex<BackendState>);

impl Drop for ManagedBackend {
    fn drop(&mut self) {
        if let Ok(mut guard) = self.0.lock() {
            shutdown_backend_state(&mut guard);
        }
    }
}

#[cfg(windows)]
fn attach_kill_on_close_job(child: &Child) -> isize {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::Foundation::CloseHandle;
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };

    unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if job.is_null() {
            return 0;
        }
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        let ok = SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            &info as *const _ as *const _,
            std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        );
        if ok == 0 {
            CloseHandle(job);
            return 0;
        }
        let proc_handle = child.as_raw_handle() as _;
        if AssignProcessToJobObject(job, proc_handle) == 0 {
            CloseHandle(job);
            return 0;
        }
        job as isize
    }
}

fn app_root_dir(app: &AppHandle) -> Result<PathBuf, String> {
    let dir = app
        .path()
        .app_data_dir()
        .map_err(|e| format!("Unable to resolve application data directory: {e}"))?;
    fs::create_dir_all(&dir).map_err(|e| format!("Unable to create app data dir: {e}"))?;
    Ok(dir)
}

fn sanitize_key(key: &str) -> Result<String, String> {
    if key.is_empty() || key.len() > 120 {
        return Err("Invalid secret key length".to_string());
    }
    if !key
        .chars()
        .all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-' || c == '.')
    {
        return Err("Secret key contains unsupported characters".to_string());
    }
    Ok(key.to_string())
}

#[cfg(windows)]
fn dpapi_protect(plain: &[u8]) -> Result<Vec<u8>, String> {
    use windows_sys::Win32::Foundation::LocalFree;
    use windows_sys::Win32::Security::Cryptography::{
        CryptProtectData, CRYPTPROTECT_UI_FORBIDDEN, CRYPT_INTEGER_BLOB,
    };

    let mut input = CRYPT_INTEGER_BLOB {
        cbData: plain.len() as u32,
        pbData: plain.as_ptr() as *mut u8,
    };
    let mut output = CRYPT_INTEGER_BLOB {
        cbData: 0,
        pbData: std::ptr::null_mut(),
    };
    let ok = unsafe {
        CryptProtectData(
            &mut input,
            std::ptr::null(),
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            CRYPTPROTECT_UI_FORBIDDEN,
            &mut output,
        )
    };
    if ok == 0 {
        return Err("Windows DPAPI encryption failed".to_string());
    }
    let bytes =
        unsafe { std::slice::from_raw_parts(output.pbData, output.cbData as usize) }.to_vec();
    unsafe {
        LocalFree(output.pbData as _);
    }
    Ok(bytes)
}

#[cfg(windows)]
fn dpapi_unprotect(cipher: &[u8]) -> Result<Vec<u8>, String> {
    use windows_sys::Win32::Foundation::LocalFree;
    use windows_sys::Win32::Security::Cryptography::{
        CryptUnprotectData, CRYPTPROTECT_UI_FORBIDDEN, CRYPT_INTEGER_BLOB,
    };

    let mut input = CRYPT_INTEGER_BLOB {
        cbData: cipher.len() as u32,
        pbData: cipher.as_ptr() as *mut u8,
    };
    let mut output = CRYPT_INTEGER_BLOB {
        cbData: 0,
        pbData: std::ptr::null_mut(),
    };
    let ok = unsafe {
        CryptUnprotectData(
            &mut input,
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            CRYPTPROTECT_UI_FORBIDDEN,
            &mut output,
        )
    };
    if ok == 0 {
        return Err("Windows DPAPI decryption failed".to_string());
    }
    let bytes =
        unsafe { std::slice::from_raw_parts(output.pbData, output.cbData as usize) }.to_vec();
    unsafe {
        LocalFree(output.pbData as _);
    }
    Ok(bytes)
}

#[cfg(not(windows))]
fn dpapi_protect(plain: &[u8]) -> Result<Vec<u8>, String> {
    Ok(plain.to_vec())
}

#[cfg(not(windows))]
fn dpapi_unprotect(cipher: &[u8]) -> Result<Vec<u8>, String> {
    Ok(cipher.to_vec())
}

fn secret_path(app: &AppHandle, key: &str) -> Result<PathBuf, String> {
    let clean = sanitize_key(key)?;
    let creds_dir = app_root_dir(app)?.join("credentials");
    fs::create_dir_all(&creds_dir).map_err(|e| format!("Failed creating credentials dir: {e}"))?;
    Ok(creds_dir.join(format!("{clean}.dpapi")))
}

#[tauri::command]
fn store_secure_secret(app: AppHandle, key: String, value: String) -> Result<(), String> {
    let path = secret_path(&app, &key)?;
    let encrypted = dpapi_protect(value.as_bytes())?;
    let pending = path.with_extension(format!("tmp-{}", random_hex(16)));
    let write = || -> std::io::Result<()> {
        use std::io::Write;
        let mut file = fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&pending)?;
        file.write_all(&encrypted)?;
        file.sync_all()?;
        drop(file);
        fs::rename(&pending, &path)
    };
    let result = write().map_err(|e| format!("Failed writing protected credential: {e}"));
    if result.is_err() {
        let _ = fs::remove_file(pending);
    }
    result
}

#[tauri::command]
fn load_secure_secret(app: AppHandle, key: String) -> Result<Option<String>, String> {
    let path = secret_path(&app, &key)?;
    if !path.exists() {
        return Ok(None);
    }
    let encrypted =
        fs::read(&path).map_err(|e| format!("Failed reading protected credential: {e}"))?;
    match dpapi_unprotect(&encrypted) {
        Ok(plain) => Ok(Some(String::from_utf8_lossy(&plain).to_string())),
        Err(_) => Ok(None),
    }
}

#[tauri::command]
fn delete_secure_secret(app: AppHandle, key: String) -> Result<(), String> {
    let path = secret_path(&app, &key)?;
    if path.exists() {
        fs::remove_file(path).map_err(|e| format!("Failed deleting credential: {e}"))?;
    }
    Ok(())
}

fn random_hex(bytes_len: usize) -> String {
    let mut buf = vec![0u8; bytes_len];
    rand::thread_rng().fill_bytes(&mut buf);
    buf.iter().map(|b| format!("{b:02x}")).collect()
}

fn get_or_create_jwt_secret(app: &AppHandle) -> Result<String, String> {
    let config_dir = app_root_dir(app)?.join("config");
    fs::create_dir_all(&config_dir).map_err(|e| format!("Failed creating config dir: {e}"))?;
    let key_file = config_dir.join("jwt_secret.dpapi");
    match fs::read(&key_file) {
        Ok(raw) => {
            let plain = dpapi_unprotect(&raw).map_err(|_| {
                "Existing backend signing key cannot be decrypted; workspace was left unchanged"
                    .to_string()
            })?;
            let secret = String::from_utf8(plain).map_err(|_| {
                "Existing backend signing key is invalid; workspace was left unchanged".to_string()
            })?;
            let secret = secret.trim();
            if secret.len() < 32 {
                return Err(
                    "Existing backend signing key is invalid; workspace was left unchanged"
                        .to_string(),
                );
            }
            return Ok(secret.to_string());
        }
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => {}
        Err(err) => {
            return Err(format!(
                "Failed reading existing backend signing key: {err}"
            ))
        }
    }
    let fresh = random_hex(32);
    let protected = dpapi_protect(fresh.as_bytes())?;
    // Refuse to overwrite another instance's key. Never silently rotate a
    // previously persisted secret and invalidate users' sessions.
    use std::io::Write;
    let mut created = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&key_file)
        .map_err(|e| format!("Failed creating backend signing key: {e}"))?;
    created
        .write_all(&protected)
        .and_then(|_| created.sync_all())
        .map_err(|e| format!("Failed storing backend signing key: {e}"))?;
    Ok(fresh)
}

fn resolve_backend_executable(app: &AppHandle) -> Option<PathBuf> {
    if let Ok(res_dir) = app.path().resource_dir() {
        let bundled = res_dir.join("backend").join("argus-backend.exe");
        if bundled.is_file() {
            return Some(bundled);
        }
        let nested = res_dir
            .join("resources")
            .join("backend")
            .join("argus-backend.exe");
        if nested.is_file() {
            return Some(nested);
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            let direct = dir.join("backend").join("argus-backend.exe");
            if direct.is_file() {
                return Some(direct);
            }
        }
    }
    // Development fallback when running `tauri dev` from desktop/src-tauri
    #[cfg(debug_assertions)]
    let dev_path = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .join("backend")
        .join("dist")
        .join("argus-backend")
        .join("argus-backend.exe");
    #[cfg(debug_assertions)]
    if dev_path.is_file() {
        return Some(dev_path);
    }
    None
}

fn local_agent(timeout: Duration) -> ureq::Agent {
    ureq::AgentBuilder::new()
        .try_proxy_from_env(false)
        .redirects(0)
        .timeout(timeout)
        .build()
}

fn check_health(port: u16, handshake: &str) -> bool {
    if port == 0 || handshake.is_empty() {
        return false;
    }
    let url = format!("http://127.0.0.1:{port}/api/v1/internal/desktop-ready");
    matches!(
        local_agent(Duration::from_millis(900))
            .get(&url)
            .set("X-ARGUS-Handshake", handshake)
            .call(),
        Ok(response) if response.status() == 204,
    )
}

fn local_backend_info(
    port: u16,
    data_dir: &Path,
    recovered: bool,
    access_key: &str,
) -> LocalBackendInfo {
    LocalBackendInfo {
        base_url: format!("http://127.0.0.1:{port}"),
        port,
        data_dir: data_dir.to_string_lossy().to_string(),
        status: if recovered { "recovered" } else { "running" }.into(),
        access_key: access_key.into(),
    }
}

struct ReadinessFile(PathBuf);

impl Drop for ReadinessFile {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

fn published_port(path: &Path) -> Option<u16> {
    let value = fs::read_to_string(path).ok()?;
    let port: u16 = value.trim().parse().ok()?;
    (port != 0).then_some(port)
}

fn start_or_recover(app: &AppHandle, force_restart: bool) -> Result<LocalBackendInfo, String> {
    let root = app_root_dir(app)?;
    let data_dir = root.join("data");
    let logs_dir = root.join("logs");
    let exports_dir = root.join("exports");
    let temp_dir = root.join("tmp");
    for d in [&data_dir, &logs_dir, &exports_dir, &temp_dir] {
        fs::create_dir_all(d).map_err(|e| format!("Failed creating {}: {e}", d.display()))?;
    }

    let state = app.state::<ManagedBackend>();
    let mut guard = state
        .0
        .lock()
        .map_err(|_| "Backend state lock poisoned".to_string())?;
    let is_running = guard
        .child
        .as_mut()
        .is_some_and(|child| matches!(child.try_wait(), Ok(None)));
    if !force_restart && is_running && check_health(guard.port, &guard.handshake) {
        return Ok(local_backend_info(
            guard.port,
            &data_dir,
            false,
            &guard.access_key,
        ));
    }
    let recovered = guard.child.is_some();
    // Never start a replacement until the previous process has been reaped.
    shutdown_backend_state(&mut guard);

    let exe = resolve_backend_executable(app).ok_or_else(|| {
        "Bundled ARGUS backend executable was not found. Reinstall ARGUS or switch to Connected Server mode.".to_string()
    })?;
    let handshake = random_hex(32);
    let access_key = random_hex(32);
    let readiness = ReadinessFile(temp_dir.join(format!("backend-{}.port", random_hex(16))));
    let jwt_secret = get_or_create_jwt_secret(app)?;
    let db_path = data_dir.join("argus.db");
    let db_url = format!("sqlite:///{}", db_path.to_string_lossy().replace('\\', "/"));
    let log_file = logs_dir.join("backend.log");

    let log_stdout = fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log_file)
        .map(Stdio::from)
        .unwrap_or_else(|_| Stdio::null());
    let log_stderr = fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log_file)
        .map(Stdio::from)
        .unwrap_or_else(|_| Stdio::null());

    let mut cmd = Command::new(&exe);
    cmd.env("ARGUS_HOST", "127.0.0.1")
        .env("ARGUS_PORT", "0")
        .env("ARGUS_DESKTOP_READY_FILE", &readiness.0)
        .env("ARGUS_IGNORE_DOTENV", "1")
        .env_remove("ARGUS_EMBEDDED_ANDROID")
        .env("ARGUS_DATA_DIR", &data_dir)
        .env("ARGUS_LOG_FILE", &log_file)
        .env("ARGUS_LOCAL_HANDSHAKE", &handshake)
        .env("ARGUS_DESKTOP_ACCESS_KEY", &access_key)
        .env("ENVIRONMENT", "development")
        .env("SECRET_KEY", &jwt_secret)
        .env("DATABASE_URL", &db_url)
        .env("ARGUS_BOOTSTRAP_DEFAULT_ADMIN", "false")
        .env("ALLOW_PUBLIC_REGISTRATION", "true")
        .env("GUEST_ENABLED", "true")
        .env("ENABLE_ACTIVE_PORT_CHECKS", "false")
        .env("TRUSTED_HOSTS", "127.0.0.1,localhost")
        .env(
            "CORS_ORIGINS",
            "http://tauri.localhost,https://tauri.localhost,tauri://localhost,http://localhost:5173,http://127.0.0.1:5173",
        )
        .env("TMP", &temp_dir)
        .env("TEMP", &temp_dir)
        .stdin(Stdio::null())
        .stdout(log_stdout)
        .stderr(log_stderr);

    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);

    let child = cmd
        .spawn()
        .map_err(|e| format!("Failed starting local backend ({}): {e}", exe.display()))?;
    #[cfg(windows)]
    {
        guard.job_handle = attach_kill_on_close_job(&child);
    }
    guard.child = Some(child);
    guard.handshake = handshake;
    guard.access_key = access_key;

    let deadline = Instant::now() + Duration::from_secs(30);
    while Instant::now() < deadline {
        match guard
            .child
            .as_mut()
            .expect("child registered immediately after spawn")
            .try_wait()
        {
            Ok(Some(status)) => {
                shutdown_backend_state(&mut guard);
                return Err(format!(
                    "Local backend exited with status {status}. Check the local backend log at {}.",
                    log_file.display()
                ));
            }
            Ok(None) => {}
            Err(err) => {
                shutdown_backend_state(&mut guard);
                return Err(format!("Could not monitor local backend: {err}"));
            }
        }
        if let Some(port) = published_port(&readiness.0) {
            guard.port = port;
            if check_health(port, &guard.handshake) {
                return Ok(local_backend_info(
                    port,
                    &data_dir,
                    recovered,
                    &guard.access_key,
                ));
            }
        }
        std::thread::sleep(Duration::from_millis(200));
    }

    shutdown_backend_state(&mut guard);
    Err(format!(
        "Local backend did not become ready in 30 seconds. Check its local log at {}.",
        log_file.display()
    ))
}

#[tauri::command]
async fn ensure_local_backend(app: AppHandle) -> Result<LocalBackendInfo, String> {
    tauri::async_runtime::spawn_blocking(move || start_or_recover(&app, false))
        .await
        .map_err(|e| format!("Could not start local backend: {e}"))?
}

#[tauri::command]
async fn restart_local_backend(app: AppHandle) -> Result<LocalBackendInfo, String> {
    tauri::async_runtime::spawn_blocking(move || start_or_recover(&app, true))
        .await
        .map_err(|e| format!("Could not restart local backend: {e}"))?
}

fn shutdown_backend_state(guard: &mut BackendState) {
    let port = guard.port;
    let handshake = std::mem::take(&mut guard.handshake);
    guard.port = 0;
    guard.access_key.clear();
    if let Some(mut child) = guard.child.take() {
        // Do not wait on HTTP when the child already exited or another local
        // process has inherited the port.
        if matches!(child.try_wait(), Ok(None)) && check_health(port, &handshake) {
            let url = format!("http://127.0.0.1:{port}/api/v1/internal/shutdown");
            let _ = local_agent(Duration::from_millis(1200))
                .post(&url)
                .set("X-ARGUS-Handshake", &handshake)
                .call();
            let deadline = Instant::now() + Duration::from_secs(3);
            while Instant::now() < deadline {
                if let Ok(Some(_)) = child.try_wait() {
                    break;
                }
                std::thread::sleep(Duration::from_millis(100));
            }
        }
        let _ = child.kill();
        let _ = child.wait();
    }
    #[cfg(windows)]
    if guard.job_handle != 0 {
        unsafe {
            windows_sys::Win32::Foundation::CloseHandle(guard.job_handle as _);
        }
        guard.job_handle = 0;
    }
}

fn shutdown_local_backend(app: &AppHandle) {
    let state = app.state::<ManagedBackend>();
    if let Ok(mut guard) = state.0.lock() {
        shutdown_backend_state(&mut guard);
    };
}

#[tauri::command]
fn window_close(window: tauri::WebviewWindow) -> Result<(), String> {
    window.close().map_err(|e| e.to_string())
}

#[tauri::command]
fn window_minimize(window: tauri::WebviewWindow) -> Result<(), String> {
    window.minimize().map_err(|e| e.to_string())
}

#[tauri::command]
fn window_toggle_maximize(window: tauri::WebviewWindow) -> Result<bool, String> {
    let currently_max = window.is_maximized().map_err(|e| e.to_string())?;
    if currently_max {
        window.unmaximize().map_err(|e| e.to_string())?;
        Ok(false)
    } else {
        window.maximize().map_err(|e| e.to_string())?;
        Ok(true)
    }
}

#[tauri::command]
fn window_toggle_fullscreen(window: tauri::WebviewWindow) -> Result<bool, String> {
    let currently_fs = window.is_fullscreen().map_err(|e| e.to_string())?;
    let next = !currently_fs;
    window.set_fullscreen(next).map_err(|e| e.to_string())?;
    Ok(next)
}

#[tauri::command]
fn window_is_fullscreen(window: tauri::WebviewWindow) -> Result<bool, String> {
    window.is_fullscreen().map_err(|e| e.to_string())
}

fn validated_external_url(raw: &str) -> Result<tauri::Url, String> {
    let candidate = raw.trim();
    if candidate.chars().any(|c| c.is_control()) {
        return Err("Invalid characters in URL".to_string());
    }
    let url = tauri::Url::parse(candidate).map_err(|_| "Invalid external URL".to_string())?;
    if !matches!(url.scheme(), "https" | "http") || url.host_str().is_none() {
        return Err("Only HTTP or HTTPS external URLs are permitted".to_string());
    }
    if !url.username().is_empty() || url.password().is_some() {
        return Err("External URLs cannot contain credentials".to_string());
    }
    Ok(url)
}

#[tauri::command]
fn open_external_url(url: String) -> Result<(), String> {
    let url = validated_external_url(&url)?;
    let trimmed = url.as_str();
    #[cfg(windows)]
    {
        #[link(name = "shell32")]
        extern "system" {
            fn ShellExecuteW(
                hwnd: *mut std::ffi::c_void,
                operation: *const u16,
                file: *const u16,
                parameters: *const u16,
                directory: *const u16,
                show_command: i32,
            ) -> isize;
        }
        let verb = [b'o' as u16, b'p' as u16, b'e' as u16, b'n' as u16, 0];
        let target: Vec<u16> = trimmed.encode_utf16().chain(Some(0)).collect();
        let result = unsafe {
            ShellExecuteW(
                std::ptr::null_mut(),
                verb.as_ptr(),
                target.as_ptr(),
                std::ptr::null(),
                std::ptr::null(),
                1,
            )
        };
        return if result > 32 {
            Ok(())
        } else {
            Err(format!(
                "Windows could not open the URL (shell status {result})"
            ))
        };
    }
    #[cfg(target_os = "macos")]
    {
        Command::new("open")
            .arg(trimmed)
            .spawn()
            .map_err(|e| format!("Failed opening external URL: {e}"))?;
        return Ok(());
    }
    #[cfg(all(unix, not(target_os = "macos")))]
    {
        Command::new("xdg-open")
            .arg(trimmed)
            .spawn()
            .map_err(|e| format!("Failed opening external URL: {e}"))?;
        Ok(())
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .manage(ManagedBackend(Mutex::new(BackendState {
            child: None,
            port: 0,
            handshake: String::new(),
            access_key: String::new(),
            #[cfg(windows)]
            job_handle: 0,
        })))
        .invoke_handler(tauri::generate_handler![
            ensure_local_backend,
            restart_local_backend,
            store_secure_secret,
            load_secure_secret,
            delete_secure_secret,
            window_close,
            window_minimize,
            window_toggle_maximize,
            window_toggle_fullscreen,
            window_is_fullscreen,
            open_external_url,
        ])
        .build(tauri::generate_context!())
        .expect("error while building ARGUS desktop shell");

    app.run(|app_handle, event| {
        if matches!(event, RunEvent::Exit) {
            shutdown_local_backend(app_handle);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::validated_external_url;

    #[test]
    fn opens_only_http_urls_without_credentials() {
        assert!(validated_external_url("https://example.com/callback?state=test").is_ok());
        assert!(validated_external_url("http://127.0.0.1:8000/").is_ok());
        assert!(validated_external_url("file:///C:/Windows/notepad.exe").is_err());
        assert!(validated_external_url("https://user:password@example.com/").is_err());
        assert!(validated_external_url("https://example.com/\nother").is_err());
    }
}
