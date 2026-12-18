"use strict";

// A process-wide cancellation token for long-running operations. The plugin
// drives one operation at a time (buttons are disabled while busy), so a
// singleton is safe: reset before each operation, request on user cancel,
// and long loops/fetches poll isCancelled() to stop early.
let token = { cancelled: false };

function resetToken() { token = { cancelled: false }; }
function requestCancel() { token.cancelled = true; return true; }
function isCancelled() { return token.cancelled; }

module.exports = { resetToken, requestCancel, isCancelled };
