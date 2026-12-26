# AutoPress

## Platform
- Windows 10/11 x64 only.
- Python 3.12.
- PySide6 Essentials.
- UI must be written in Python code.

## Architecture
- core: recording, playback and event models.
- backends: Windows input integration.
- storage: macros and settings.
- ui: windows, overlay and system tray.
- tests: automated tests.
- legacy: original implementation.

## Development rules
- Keep UI independent from business logic.
- Use type annotations.
- Avoid unnecessary dependencies.
- Preserve backward compatibility with saved macros.
- Use versioned JSON schemas.
- Never execute code from macro files.
- Keep recordings local and private.
- Recording must require explicit user activation.
- Provide emergency playback cancellation.
- Release held keys and buttons after playback.
- Use RustDesk only as a technical reference for reliability.
- Review third-party licenses before reusing code.
- Do not modify Windows security settings.
- Do not introduce kernel drivers without explicit approval.
- Run tests and lint checks before committing.

## Distribution
- Standalone Windows executable.
- No installed Python required.
- No internet connection required.
- Packaged executable must request administrator privileges via UAC.
- Distribute one `AutoPress.exe` with Portable and Installed modes.
- Keep recording, playback, visualization, settings, macro management and update checks available in Portable mode.
- Offer installation at ordinary Portable startup until the user disables the offer. Keep installation available from the tray and settings.
- Share `%LOCALAPPDATA%\AutoPress` between modes and preserve existing settings and macro formats.
- Install under the Windows Program Files known folder with explicit consent and a verified signed release manifest.
- Keep Portable updates manual. Reserve transactional replacement, recovery and autostart for protected installations.
- Keep first-install and removal operations scoped to the managed installation. Preserve user data on removal.

## Git
- Main branch: main.
- Develop 0.6.0 on `feature/0.6.0`. Merge, tag and release only with separate approval.
- Use descriptive commits.
- Never commit recordings or local settings.

## Overlay-first interface
- Use an overlay-first architecture without a mandatory main window.
- All primary functionality must be accessible through keyboard shortcuts.
- Support system tray operation and overlay restoration.
- Provide contextual help based on the current application state.
- Follow progressive disclosure UX principles.
- Allow users to collapse and expand keyboard shortcut hints.
- Keep a minimal help hint when idle and hints are collapsed.
- Always indicate active recording and playback.
- Keep emergency cancellation available in every mode.
- Support configurable overlay opacity from 20 to 100 percent.
- Support keyboard-controlled overlay positioning.
- Support keyboard-controlled monitor selection.
- Persist overlay position, opacity, monitor and help preferences.
- Restore a safe default position if a monitor becomes unavailable.
- Do not steal application focus during normal overlay operation.
- Allow mouse input to pass through the passive overlay.
- Provide keyboard-controlled macro selection and management.
- Support configurable global keyboard shortcuts.
- Detect and report keyboard shortcut registration conflicts.
- Exclude application control shortcuts from recorded macros.
- Use a centralized application state machine.
- Prevent recording and playback from running simultaneously.

## Multi-monitor support
- Support the entire Windows virtual desktop.
- Support negative monitor coordinates.
- Support different resolutions and per-monitor DPI scaling.
- Keep native input coordinates separate from Qt logical coordinates.
- Handle monitor connection and disconnection.
- Validate display configuration before macro playback.
- Warn users when the display configuration differs from the recording.
- Test recording and playback across multiple monitors.

## UX and implementation references
- https://www.nngroup.com/articles/help-and-documentation/
- https://www.nngroup.com/articles/onboarding-tutorials/
- https://learn.microsoft.com/en-us/windows/desktop/uxguide/inter-accessibility
- https://doc.qt.io/qt-6/highdpi.html
- https://doc.qt.io/qt-6/qscreen.html
- https://doc.qt.io/qt-6/qwidget.html
- https://doc.qt.io/qt-6/qsystemtrayicon.html

## Emergency controls
- Preserve F12 as the primary emergency stop during active sessions.
- Provide Ctrl+Alt+Esc as a registered fallback shortcut.
- Keep emergency cancellation independent of overlay visibility.
- Release all simulated keys and mouse buttons after cancellation.
- Decode keyboard events only during explicit macro recording. Opt-in activity history may
  count physical presses without capturing key identities, text, or sequences.
- Emergency monitoring must not store keyboard events.

## Scenario visualization
- Keep scenario visualization independent from input playback.
- Never modify recorded events during visualization.
- Preserve original action numbers and playback event indices.
- Compress repeated actions for display only.
- Use click-through windows without stealing focus.
- Keep action labels separated whenever screen space permits.
- Report actions that cannot fit on the screen.
- Separate native desktop coordinates from logical UI coordinates.
- Assign actions to monitors before spatial grouping.
- Preserve playback progress during display configuration changes.

## Performance
- Cache static scenario graphics.
- Do not rebuild static graphics during ordinary progress updates.
- Use spatial indexing for trajectory collision detection.
- Preserve exact geometric intersection checks.
- Benchmark significant rendering changes.
- Target initial rendering below 500 ms for the reference benchmark.
- Target average progress updates below 16.7 ms.
- Do not sacrifice playback accuracy for rendering performance.

## Benchmark architecture
- Benchmark production implementations directly from src.
- Never duplicate production algorithms in benchmark scripts.
- Keep synthetic workload generation separate from production logic.
- Use independent reference implementations only for correctness verification.
- Exercise the same execution paths used by the application.
- Benchmark CPU, GPU and automatic fallback through production rendering interfaces.
- Measure asynchronous rendering through actual completion.
- Preserve normal Qt update scheduling and regional repaint behavior.
- Never force full repainting when measuring incremental rendering.
- Use safe simulated input backends for automated playback benchmarks.
- Separate workload generation, validation and measured execution time.
- Record workload seeds and support deterministic replay.
- Use identical workloads for CPU and GPU comparisons.
- Record requested and actual rendering backends.
- Record application version, Git commit, working tree status and hardware.
- Version benchmark schemas and preserve historical results.
- Compare only compatible benchmark configurations.
- Keep profiling instrumentation separate from production algorithms.
- Update benchmarks when public interfaces or workload requirements change, not when internal algorithms change.
- Preserve existing workload profiles and correctness checks.
- Store benchmark reports outside the tracked source tree.

## Release management
- Keep application version centralized in src/version.py.
- Maintain README.md and CHANGELOG.md.
- Run lint, type checks and automated tests before building.
- Build releases using build.ps1.
- Verify executable metadata and UAC requirements.
- Preserve compatibility with previously saved macros.
- Verify packaged execution before creating a release tag.
- Archive previous executable versions locally.
- Never commit build artifacts or profiling output.
- Document unverified platform configurations and known limitations.

## Automatic updates
- Use the official Dilichan/AutoPress GitHub repository.
- Check for stable releases only.
- Perform network requests outside the UI thread.
- Start automatic checks only while the application is idle.
- Defer notifications until recording and playback are inactive.
- Allow users to disable automatic update checks.
- Keep manual update checks available.
- Require explicit consent before downloading and installing updates.
- Verify signed release manifests using an embedded public key.
- Verify executable size and SHA-256 before installation.
- Never execute unverified update files.
- Restrict download sources and validate redirects.
- Never store private signing keys in the repository.
- Preserve recordings and user settings during updates.
- Support recovery from failed executable replacement.
- Do not automatically replace development builds.
- Keep recording and playback available without internet access.
- Test update logic without requiring network access.
