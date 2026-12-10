use rand::RngCore;
use serde::Serialize;
use std::fs;
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Manager, RunEvent, State};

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
}

struct BackendState {
    child: Option<Child>,
    port: u16,
    handshake: String,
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
    let bytes = unsafe { std::slice::from_raw_parts(output.pbData, output.cbData as usize) }.to_vec();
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
    let bytes = unsafe { std::slice::from_raw_parts(output.pbData, output.cbData as usize) }.to_vec();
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
    fs::write(path, encrypted).map_err(|e| format!("Failed writing protected credential: {e}"))
}

#[tauri::command]
fn load_secure_secret(app: AppHandle, key: String) -> Result<Option<String>, String> {
    let path = secret_path(&app, &key)?;
    if !path.exists() {
        return Ok(None);
    }
    let encrypted = fs::read(&path).map_err(|e| format!("Failed reading protected credential: {e}"))?;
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
    if key_file.exists() {
        if let Ok(raw) = fs::read(&key_file) {
            if let Ok(plain) = dpapi_unprotect(&raw) {
                let s = String::from_utf8_lossy(&plain).trim().to_string();
                if s.len() >= 32 {
                    return Ok(s);
                }
            }
        }
    }
    let fresh = random_hex(32);
    let protected = dpapi_protect(fresh.as_bytes())?;
    fs::write(&key_file, protected).map_err(|e| format!("Failed storing backend signing key: {e}"))?;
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
    let dev_path = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .join("backend")
        .join("dist")
        .join("argus-backend")
        .join("argus-backend.exe");
    if dev_path.is_file() {
        return Some(dev_path);
    }
    None
}

fn allocate_loopback_port() -> Result<u16, String> {
    let listener = TcpListener::bind("127.0.0.1:0")
        .map_err(|e| format!("Failed allocating loopback port: {e}"))?;
    let port = listener
        .local_addr()
        .map_err(|e| format!("Failed reading allocated port: {e}"))?
        .port();
    drop(listener);
    Ok(port)
}

fn check_health(port: u16) -> bool {
    let url = format!("http://127.0.0.1:{port}/api/health");
    let agent = ureq::AgentBuilder::new()
        .timeout(Duration::from_millis(900))
        .build();
    match agent.get(&url).call() {
        Ok(resp) => resp.status() == 200,
        Err(_) => false,
    }
}

fn read_tail(path: &Path, max_chars: usize) -> String {
    match fs::read_to_string(path) {
        Ok(content) => {
            let len = content.len();
            if len <= max_chars {
                content
            } else {
                content[len - max_chars..].to_string()
            }
        }
        Err(_) => String::new(),
    }
}

#[tauri::command]
fn ensure_local_backend(app: AppHandle, state: State<'_, ManagedBackend>) -> Result<LocalBackendInfo, String> {
    let root = app_root_dir(&app)?;
    let data_dir = root.join("data");
    let logs_dir = root.join("logs");
    let exports_dir = root.join("exports");
    let temp_dir = root.join("tmp");
    for d in [&data_dir, &logs_dir, &exports_dir, &temp_dir] {
        fs::create_dir_all(d).map_err(|e| format!("Failed creating {}: {e}", d.display()))?;
    }

    let mut guard = state
        .0
        .lock()
        .map_err(|_| "Backend state lock poisoned".to_string())?;

    if let Some(child) = guard.child.as_mut() {
        match child.try_wait() {
            Ok(None) => {
                if check_health(guard.port) {
                    return Ok(LocalBackendInfo {
                        base_url: format!("http://127.0.0.1:{}", guard.port),
                        port: guard.port,
                        data_dir: data_dir.to_string_lossy().to_string(),
                        status: "running".to_string(),
                    });
                }
            }
            _ => {
                guard.child = None;
            }
        }
    }

    let exe = resolve_backend_executable(&app).ok_or_else(|| {
        "Bundled ARGUS backend executable was not found. Reinstall ARGUS or switch to Connected Server mode.".to_string()
    })?;
    let port = allocate_loopback_port()?;
    let handshake = random_hex(24);
    let jwt_secret = get_or_create_jwt_secret(&app)?;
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
        .env("ARGUS_PORT", port.to_string())
        .env("ARGUS_DATA_DIR", &data_dir)
        .env("ARGUS_LOG_FILE", &log_file)
        .env("ARGUS_LOCAL_HANDSHAKE", &handshake)
        .env("ENVIRONMENT", "development")
        .env("SECRET_KEY", &jwt_secret)
        .env("DATABASE_URL", &db_url)
        .env("ARGUS_BOOTSTRAP_DEFAULT_ADMIN", "false")
        .env("ALLOW_PUBLIC_REGISTRATION", "true")
        .env("GUEST_ENABLED", "true")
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

    let mut child = cmd
        .spawn()
        .map_err(|e| format!("Failed starting local backend ({}): {e}", exe.display()))?;

    let deadline = Instant::now() + Duration::from_secs(25);
    while Instant::now() < deadline {
        if let Ok(Some(status)) = child.try_wait() {
            let excerpt = read_tail(&log_file, 600);
            return Err(format!(
                "Local backend exited prematurely with status {status}. Check {}: {excerpt}",
                log_file.display()
            ));
        }
        if check_health(port) {
            #[cfg(windows)]
            let job = attach_kill_on_close_job(&child);
            guard.child = Some(child);
            guard.port = port;
            guard.handshake = handshake;
            #[cfg(windows)]
            {
                if guard.job_handle != 0 {
                    unsafe {
                        windows_sys::Win32::Foundation::CloseHandle(guard.job_handle as _);
                    }
                }
                guard.job_handle = job;
            }
            return Ok(LocalBackendInfo {
                base_url: format!("http://127.0.0.1:{port}"),
                port,
                data_dir: data_dir.to_string_lossy().to_string(),
                status: "running".to_string(),
            });
        }
        std::thread::sleep(Duration::from_millis(250));
    }

    let _ = child.kill();
    let _ = child.wait();
    let excerpt = read_tail(&log_file, 600);
    Err(format!(
        "Timed out waiting for local ARGUS backend health check on 127.0.0.1:{port}. Log: {excerpt}"
    ))
}

fn shutdown_backend_state(guard: &mut BackendState) {
    let port = guard.port;
    let handshake = guard.handshake.clone();
    if let Some(mut child) = guard.child.take() {
        if port > 0 && !handshake.is_empty() {
            let url = format!("http://127.0.0.1:{port}/api/v1/internal/shutdown");
            let agent = ureq::AgentBuilder::new()
                .timeout(Duration::from_millis(1200))
                .build();
            let _ = agent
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

#[tauri::command]
fn open_external_url(url: String) -> Result<(), String> {
    let trimmed = url.trim();
    if !(trimmed.starts_with("https://") || trimmed.starts_with("http://")) {
        return Err("Only http:// or https:// external URLs are permitted".to_string());
    }
    if trimmed.contains(['\r', '\n', '\0']) {
        return Err("Invalid characters in URL".to_string());
    }
    #[cfg(windows)]
    {
        Command::new("rundll32.exe")
            .args(["url.dll,FileProtocolHandler", trimmed])
            .creation_flags(CREATE_NO_WINDOW)
            .spawn()
            .map_err(|e| format!("Failed opening external URL: {e}"))?;
        return Ok(());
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
            #[cfg(windows)]
            job_handle: 0,
        })))
        .invoke_handler(tauri::generate_handler![
            ensure_local_backend,
            store_secure_secret,
            load_secure_secret,
            delete_secure_secret,
            window_minimize,
            window_toggle_maximize,
            window_toggle_fullscreen,
            window_is_fullscreen,
            open_external_url,
        ])
        .build(tauri::generate_context!())
        .expect("error while building ARGUS desktop shell");

    app.run(|app_handle, event| {
        if matches!(
            event,
            RunEvent::WindowEvent {
                event: tauri::WindowEvent::CloseRequested { .. },
                ..
            } | RunEvent::ExitRequested { .. }
                | RunEvent::Exit
        ) {
            shutdown_local_backend(app_handle);
        }
    });
}
