"use strict";

/** Register the stable renderer contract in one auditable place. */
function registerIpcHandlers(ipcMain, handlers) {
  for (const [channel, handler] of Object.entries(handlers)) ipcMain.handle(channel, handler);
}

module.exports = { registerIpcHandlers };
