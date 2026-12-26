# FPS collector

The collector, trace session, frame window, and recovery headers are adapted from [FluxTop at `8c32300`](https://github.com/Dilichan/FluxTop/tree/8c32300). The original MIT notice is available in `licenses/FluxTop.txt`.

AutoPress supplies a bounded snapshot of the target window and its visible children, a process-local C ABI, and a separate `AutoPress.Presentation` ETW namespace. The collector measures successful DXGI/D3D9 Present calls. Unsupported providers, lost events, ambiguous swap chains, and unconfirmed process identities yield an unavailable reading. This metric represents presentation submissions from the application.
