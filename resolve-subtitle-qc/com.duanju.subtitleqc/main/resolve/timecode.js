"use strict";

// 丢帧时间码（29.97/59.94 时间线默认）与真实帧号的 SMPTE 标准换算。
// 此前两种时间码共用非丢帧公式，起始 TC 01:00:00;00 每满 1 小时偏差
// 108 帧（约 3.6 秒），导致跳转/冻结定位到错误帧。

function isDropFrameTimecode(timecode) {
  return String(timecode || "").includes(";");
}

function dropFrameParams(fps) {
  const nominalFps = Math.max(1, Math.round(Number(fps) || 0));
  const dropFrames = Math.round(nominalFps * 0.066666);
  // 29.97: 每分钟跳 2 帧（第 10 分钟不跳），每小时有效帧数 107892
  const framesPerMinMinusDrop = Math.round(nominalFps * 60) - dropFrames;
  const framesPer10Min = framesPerMinMinusDrop * 10 + dropFrames;
  const framesPerHour = framesPer10Min * 6;
  return { dropFrames, framesPerHour, framesPer10Min, framesPerMinMinusDrop };
}

function timecodeToFrames(timecode, fps) {
  const safeFps = Math.max(1, Math.round(Number(fps) || 0));
  const values = String(timecode || "00:00:00:00").split(/[:;]/).map(Number);
  if (values.length !== 4 || values.some(Number.isNaN)) return 0;
  const [h, m, s, f] = values;
  if (isDropFrameTimecode(timecode)) {
    // 丢帧时间码：除每第 10 分钟外，每分钟跳过 2 帧（29.97/59.94）
    const { framesPerHour, framesPer10Min, framesPerMinMinusDrop } = dropFrameParams(safeFps);
    return framesPerHour * h + framesPer10Min * Math.floor(m / 10) + framesPerMinMinusDrop * (m % 10) + s * safeFps + f;
  }
  return Math.round(((h * 3600 + m * 60 + s) * safeFps) + f);
}

function framesToTimecode(frame, fps, dropFrame = false) {
  const safeFps = Math.max(1, Math.round(Number(fps) || 0));
  const safeFrame = Math.max(0, Math.round(Number(frame) || 0));
  if (dropFrame) {
    const { framesPerHour, framesPer10Min, framesPerMinMinusDrop } = dropFrameParams(safeFps);
    const hours = Math.floor(safeFrame / framesPerHour);
    let rem = safeFrame - hours * framesPerHour;
    const tens = Math.floor(rem / framesPer10Min);
    rem -= tens * framesPer10Min;
    const minutes = tens * 10 + Math.floor(rem / framesPerMinMinusDrop);
    rem -= Math.floor(rem / framesPerMinMinusDrop) * framesPerMinMinusDrop;
    const seconds = Math.floor(rem / safeFps);
    const f = rem - seconds * safeFps;
    return [hours, minutes, seconds, f].map((value) => String(value).padStart(2, "0")).join(";");
  }
  const ff = safeFrame % safeFps;
  const totalSeconds = Math.floor(safeFrame / safeFps);
  const ss = totalSeconds % 60;
  const mm = Math.floor(totalSeconds / 60) % 60;
  const hh = Math.floor(totalSeconds / 3600);
  return [hh, mm, ss, ff].map((value) => String(value).padStart(2, "0")).join(":");
}

module.exports = { framesToTimecode, timecodeToFrames, isDropFrameTimecode };
