//! Opt-in graphical Code - OSS workbench launcher.
//!
//! This is an external workbench, not an embedded Chromium surface. Running an
//! existing Code - OSS/VS Code compatible executable delegates its actual
//! extension host, VS Code API, webviews and UI to that executable, rather than
//! pretending that croft's native extension manifests implement those APIs.
//! The normal `croft` launch remains entirely terminal-native.

use std::path::{Path, PathBuf};
use std::process::{Command, ExitStatus};

use anyhow::{Context, Result, bail};

/// Prefer unbranded Code - OSS, but accept other compatible installations.
/// A user-supplied executable always takes precedence.
const CANDIDATES: &[&str] = &["code-oss", "codium", "code", "code-insiders"];

/// Select a graphical workbench executable. Only the provided program name
/// or known candidates are passed to Command; no shell interpolation.
pub(crate) fn resolve_program(explicit: Option<&Path>) -> Result<PathBuf> {
    if let Some(program) = explicit {
        if program.as_os_str().is_empty() {
            bail!("--program requires an executable path or command");
        }
        // A bare command must be discoverable through PATH. A path containing
        // a separator is left for the OS to resolve (and report if missing).
        if program.components().count() == 1 {
            let name = program.to_string_lossy();
            if let Some(found) = crate::proc::find::on_path(&name) {
                return Ok(found);
            }
            bail!("VS Code executable {name:?} not found on PATH");
        }
        return Ok(program.to_path_buf());
    }
    for candidate in CANDIDATES {
        if let Some(found) = crate::proc::find::on_path(candidate) {
            return Ok(found);
        }
    }
    bail!(
        "No graphical Code - OSS workbench found. Install code-oss, codium, or code, \
         or use 'croft vscode --program /path/to/executable'. \
         The native terminal editor remains available as 'croft'."
    );
}

/// Launch a full graphical workbench on the given workspace. `--wait` keeps
/// the CLI attached until the graphical editor closes. No download or
/// extension installation happens implicitly.
pub(crate) fn run(
    workspace: Option<&Path>,
    program: Option<&Path>,
    wait: bool,
    new_window: bool,
    extensions_dir: Option<&Path>,
) -> Result<()> {
    let program = resolve_program(program)?;
    let workspace = match workspace {
        Some(path) => path.to_path_buf(),
        None => std::env::current_dir().context("reading working directory")?,
    };
    if !workspace.exists() {
        bail!("workspace does not exist: {}", workspace.display());
    }
    let mut cmd = Command::new(&program);
    if wait {
        cmd.arg("--wait");
    }
    if new_window {
        cmd.arg("--new-window");
    }
    if let Some(dir) = extensions_dir {
        cmd.arg("--extensions-dir").arg(dir);
    }
    cmd.arg(&workspace);
    let status = cmd.status().with_context(|| {
        format!(
            "launching graphical VS Code workbench {}",
            program.display()
        )
    })?;
    check_status(status, &program)
}

fn check_status(status: ExitStatus, program: &Path) -> Result<()> {
    if status.success() {
        Ok(())
    } else {
        bail!(
            "graphical workbench {} exited with {status}",
            program.display()
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn known_candidates_are_preferentially_open_source() {
        assert_eq!(CANDIDATES.first(), Some(&"code-oss"));
        assert!(CANDIDATES.contains(&"codium"));
    }

    #[test]
    fn unknown_explicit_program_fails_cleanly() {
        let missing = Path::new("croft_missing_vscode_binary_unlikely");
        assert!(resolve_program(Some(missing)).is_err());
    }

    #[test]
    fn missing_workspace_is_rejected_before_launch() {
        let missing = Path::new("/croft_missing_workspace_unlikely_986719");
        let err = run(
            Some(missing),
            Some(Path::new("/bin/true")),
            false,
            false,
            None,
        )
        .expect_err("missing workspace must not launch");
        assert!(err.to_string().contains("workspace does not exist"));
    }

    #[cfg(unix)]
    #[test]
    fn graphical_command_forwards_workspace_and_options() {
        use std::os::unix::fs::PermissionsExt;
        let root = std::env::temp_dir().join(format!(
            "croft-vscode-launch-test-{}-{:?}",
            std::process::id(),
            std::thread::current().id()
        ));
        std::fs::create_dir_all(&root).unwrap();
        let executable = root.join("fake-code");
        let output = root.join("args");
        let script = format!(
            "#!/bin/sh\nprintf '%s\\n' \"$@\" > '{}'\n",
            output.display()
        );
        std::fs::write(&executable, script).unwrap();
        let mut permissions = std::fs::metadata(&executable).unwrap().permissions();
        permissions.set_mode(0o700);
        std::fs::set_permissions(&executable, permissions).unwrap();
        run(Some(&root), Some(&executable), true, true, Some(&root)).unwrap();
        let args = std::fs::read_to_string(&output).unwrap();
        assert_eq!(
            args.lines().collect::<Vec<_>>(),
            vec![
                "--wait",
                "--new-window",
                "--extensions-dir",
                root.to_str().unwrap(),
                root.to_str().unwrap()
            ]
        );
        std::fs::remove_dir_all(&root).unwrap();
    }
}
