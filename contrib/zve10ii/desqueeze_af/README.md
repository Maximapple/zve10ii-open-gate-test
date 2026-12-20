# In-Place De-Squeeze AF/Tracking Box Fix (`d43`–`d49`) — ZV-E10 II 1.02

> **Status: OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**

Strictly in-place inside `cpActAfWindow` (`0x128628`) & `cpActTrackingFrame` (`0x1295b4`), **0 `.text`-tail bytes**, `XN=0` compliant.
