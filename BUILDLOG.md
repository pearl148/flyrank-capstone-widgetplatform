# BUILDLOG

Where AI helped, where it was wrong, and what I changed.

- **bcrypt/passlib clash.** Signup returned a 500 with a misleading "password cannot be longer than 72 bytes" error. The cause was a version mismatch; I pinned `bcrypt==4.0.1`.
- **Hardcoded SECRET_KEY.** I moved it into `.env` before committing.
- **CORS.** The widget loaded but the config fetch was blocked. I added `CORSMiddleware` and learned the block happens in the browser, after the server answers.
- **`.key()` vs `.keys()`, and `.all()` in the wrong parentheses.** Both gave runtime errors that reading the traceback pointed straight to.
- **Placeholder pasted into a command.** I sent `<public_id>` literally and got only 404s.
- **Honeypot dropped every real visitor.** An empty string compared as "not None", so real submissions were silently discarded. I changed the check to a truthiness test.