(() => {
  "use strict";

  // Binary protocol constants (must match shared/PROTOCOL.md)
  const MAGIC_0 = 0x50; // 'P'
  const MAGIC_1 = 0x35; // '5'
  const VERSION = 0x01;
  const MSG_INPUT = 0x01;
  const MSG_HAPTIC = 0x02;
  const MSG_HANDSHAKE = 0x03;
  const TRANSPORT_WEB = 4;

  const state = {
    buttons: 0,
    lx: 0,
    ly: 0,
    rx: 0,
    ry: 0,
    l2: 0,
    r2: 0,
    touchActive: false,
    touchX: 0,
    touchY: 0,
    deadzone: 0.06,
    seq: 0,
    connected: false,
    useAudioRumble: true,
    useWebVibrate: true,
  };

  // DOM references
  const statusDot = document.getElementById("status-dot");
  const connText = document.getElementById("conn-text");
  const modalWsStatus = document.getElementById("modal-ws-status");
  const rttText = document.getElementById("rtt-text");
  const meterLarge = document.getElementById("meter-large");
  const meterSmall = document.getElementById("meter-small");
  const vibIcon = document.getElementById("vib-icon");
  const touchpad = document.getElementById("touchpad");
  const touchDot = document.getElementById("touch-dot");

  const hasNavigatorVibrate = typeof navigator.vibrate === "function";
  const vibrateSupportNote = document.getElementById("vibrate-support-note");
  vibrateSupportNote.textContent = hasNavigatorVibrate
    ? "Supported by this browser."
    : "Blocked by iOS WebKit (Brave, Safari, Chrome on iPhone cannot access Taptic Engine; WebAudio Road Rumble & Visual Meter active instead).";

  // ---------- WebAudio Sub-Bass Road Rumble Engine (Strictly PC-Game Driven) ----------
  class WebAudioRumble {
    constructor() {
      this.ctx = null;
      this.lowOsc = null;
      this.lowGain = null;
      this.highFilter = null;
      this.highGain = null;
      this.ready = false;
    }

    unlock() {
      if (this.ready) {
        if (this.ctx && this.ctx.state === "suspended") {
          this.ctx.resume().catch(() => {});
        }
        return;
      }
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      try {
        const ctx = new AudioCtx();
        // Low-frequency engine / smooth asphalt hum
        const lowOsc = ctx.createOscillator();
        lowOsc.type = "triangle";
        lowOsc.frequency.value = 52;
        const lowGain = ctx.createGain();
        lowGain.gain.value = 0;
        lowOsc.connect(lowGain).connect(ctx.destination);
        lowOsc.start();

        // Filtered noise for road gravel / tire skid chatter
        const bufSize = ctx.sampleRate;
        const noiseBuf = ctx.createBuffer(1, bufSize, ctx.sampleRate);
        const data = noiseBuf.getChannelData(0);
        for (let i = 0; i < bufSize; i++) data[i] = Math.random() * 2 - 1;

        const noiseSrc = ctx.createBufferSource();
        noiseSrc.buffer = noiseBuf;
        noiseSrc.loop = true;

        const filter = ctx.createBiquadFilter();
        filter.type = "bandpass";
        filter.frequency.value = 180;
        filter.Q.value = 1.6;

        const highGain = ctx.createGain();
        highGain.gain.value = 0;
        noiseSrc.connect(filter).connect(highGain).connect(ctx.destination);
        noiseSrc.start();

        this.ctx = ctx;
        this.lowOsc = lowOsc;
        this.lowGain = lowGain;
        this.highFilter = filter;
        this.highGain = highGain;
        this.ready = true;
      } catch (_) {}
    }

    apply(largeNorm, smallNorm, enabled) {
      if (!this.ready || !this.ctx) return;
      const t = this.ctx.currentTime;
      if (!enabled || (largeNorm <= 0.005 && smallNorm <= 0.005)) {
        this.lowGain.gain.setTargetAtTime(0, t, 0.02);
        this.highGain.gain.setTargetAtTime(0, t, 0.02);
        return;
      }
      this.lowOsc.frequency.setTargetAtTime(46 + largeNorm * 42, t, 0.03);
      this.lowGain.gain.setTargetAtTime(largeNorm * 0.22, t, 0.02);

      this.highFilter.frequency.setTargetAtTime(140 + smallNorm * 280, t, 0.03);
      this.highGain.gain.setTargetAtTime(smallNorm * 0.14, t, 0.02);
    }
  }

  const audioRumble = new WebAudioRumble();
  window.addEventListener("pointerdown", () => audioRumble.unlock(), { passive: true });

  // ---------- Binary Frame Encoding / Decoding ----------
  function encodeInputFrame(seq) {
    const buf = new ArrayBuffer(24);
    const dv = new DataView(buf);
    dv.setUint8(0, MAGIC_0);
    dv.setUint8(1, MAGIC_1);
    dv.setUint8(2, VERSION);
    dv.setUint8(3, MSG_INPUT);
    dv.setUint32(4, seq >>> 0, true);

    let btn = state.buttons >>> 0;
    if (state.l2 > 20) btn |= (1 << 16);
    if (state.r2 > 20) btn |= (1 << 17);
    if (state.touchActive) btn |= (1 << 18);
    dv.setUint32(8, btn >>> 0, true);

    dv.setInt16(12, Math.round(applyDeadzone(state.lx) * 32767), true);
    dv.setInt16(14, Math.round(applyDeadzone(state.ly) * 32767), true);
    dv.setInt16(16, Math.round(applyDeadzone(state.rx) * 32767), true);
    dv.setInt16(18, Math.round(applyDeadzone(state.ry) * 32767), true);
    dv.setUint8(20, state.l2 & 0xff);
    dv.setUint8(21, state.r2 & 0xff);
    dv.setUint8(22, state.touchActive ? (state.touchX & 0xff) : 0);
    dv.setUint8(23, state.touchActive ? (state.touchY & 0xff) : 0);
    return buf;
  }

  function encodeHandshakeFrame(tsMs) {
    const buf = new ArrayBuffer(16);
    const dv = new DataView(buf);
    dv.setUint8(0, MAGIC_0);
    dv.setUint8(1, MAGIC_1);
    dv.setUint8(2, VERSION);
    dv.setUint8(3, MSG_HANDSHAKE);
    dv.setUint32(4, tsMs >>> 0, true);
    dv.setUint8(8, 1); // iPhone Client
    dv.setUint8(9, TRANSPORT_WEB);
    dv.setUint8(10, 0); // Ping
    dv.setUint8(11, 1);
    dv.setUint32(12, 0, true);
    return buf;
  }

  function applyDeadzone(val) {
    const mag = Math.abs(val);
    if (mag < state.deadzone) return 0;
    const scaled = (mag - state.deadzone) / (1 - state.deadzone);
    return Math.max(-1, Math.min(1, val < 0 ? -scaled : scaled));
  }

  function handleIncomingBinary(buf) {
    if (!(buf instanceof ArrayBuffer) || buf.byteLength < 16) return;
    const dv = new DataView(buf);
    if (dv.getUint8(0) !== MAGIC_0 || dv.getUint8(1) !== MAGIC_1 || dv.getUint8(2) !== VERSION) return;
    const msgType = dv.getUint8(3);

    if (msgType === MSG_HAPTIC) {
      const large = dv.getUint8(8);
      const small = dv.getUint8(9);
      const flags = dv.getUint8(10);
      const lr = dv.getUint8(11);
      const lg = dv.getUint8(12);
      const lb = dv.getUint8(13);

      const largeNorm = large / 255;
      const smallNorm = small / 255;
      const active = large > 0 || small > 0;

      meterLarge.style.width = `${Math.round(largeNorm * 100)}%`;
      meterSmall.style.width = `${Math.round(smallNorm * 100)}%`;
      vibIcon.classList.toggle("active", active);
      document.documentElement.style.setProperty("--lightbar", `rgb(${lr}, ${lg}, ${lb})`);

      audioRumble.apply(largeNorm, smallNorm, state.useAudioRumble);

      if (hasNavigatorVibrate && state.useWebVibrate) {
        if (!active) {
          navigator.vibrate(0);
        } else {
          const strength = Math.max(largeNorm, smallNorm);
          const pulseMs = (flags & 0x02) ? 45 : Math.max(15, Math.round(strength * 60));
          navigator.vibrate(pulseMs);
        }
      }
    } else if (msgType === MSG_HANDSHAKE) {
      const isAck = dv.getUint8(10);
      if (isAck === 1) {
        const sentTs = dv.getUint32(4, true);
        const nowMs = Date.now() >>> 0;
        const rtt = (nowMs - sentTs) >>> 0;
        if (rtt < 2000) {
          rttText.textContent = `${rtt}ms`;
        }
      }
    }
  }

  // ---------- WebSocket Connection & Streaming ----------
  let ws = null;
  let reconnectTimer = null;
  let lastPayloadBytes = null;
  let tickCount = 0;

  function connectWS() {
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${proto}//${location.host}/ws`;
    connText.textContent = "Connecting...";
    modalWsStatus.textContent = `Connecting to ${url}`;

    ws = new WebSocket(url);
    ws.binaryType = "arraybuffer";

    ws.onopen = () => {
      state.connected = true;
      statusDot.classList.add("connected");
      connText.textContent = "PC Connected";
      modalWsStatus.textContent = `Connected (${location.host})`;
      ws.send(encodeHandshakeFrame(Date.now() >>> 0));
    };

    ws.onmessage = (evt) => handleIncomingBinary(evt.data);

    ws.onclose = () => {
      state.connected = false;
      statusDot.classList.remove("connected");
      connText.textContent = "Reconnecting...";
      rttText.textContent = "";
      modalWsStatus.textContent = "Disconnected — retrying...";
      audioRumble.apply(0, 0, false);
      clearTimeout(reconnectTimer);
      reconnectTimer = setTimeout(connectWS, 1200);
    };

    ws.onerror = () => {
      try { ws.close(); } catch (_) {}
    };
  }

  connectWS();

  // 120 Hz input polling with diff check + 24 Hz keepalive
  setInterval(() => {
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    tickCount++;
    const nextSeq = (state.seq + 1) >>> 0;
    const frame = encodeInputFrame(nextSeq);
    const bytes = new Uint8Array(frame);

    let changed = !lastPayloadBytes;
    if (!changed) {
      for (let i = 8; i < bytes.length; i++) {
        if (bytes[i] !== lastPayloadBytes[i]) {
          changed = true;
          break;
        }
      }
    }

    if (changed || tickCount % 5 === 0) {
      state.seq = nextSeq;
      lastPayloadBytes = bytes;
      ws.send(frame);
    }

    if (tickCount % 120 === 0) {
      ws.send(encodeHandshakeFrame(Date.now() >>> 0));
    }
  }, 8);

  // ---------- Multi-Touch Digital Buttons ----------
  document.querySelectorAll("[data-bit]").forEach((el) => {
    const bit = Number(el.getAttribute("data-bit"));
    const mask = (1 << bit) >>> 0;
    const activePointers = new Set();

    const update = () => {
      const pressed = activePointers.size > 0;
      if (pressed) state.buttons |= mask;
      else state.buttons &= ~mask;
      el.classList.toggle("active", pressed);
    };

    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      el.setPointerCapture(e.pointerId);
      activePointers.add(e.pointerId);
      update();
    });
    const release = (e) => {
      activePointers.delete(e.pointerId);
      update();
    };
    el.addEventListener("pointerup", release);
    el.addEventListener("pointercancel", release);
  });

  // ---------- Analog Triggers (L2 / R2) ----------
  document.querySelectorAll("[data-trigger]").forEach((el) => {
    const which = el.getAttribute("data-trigger");
    const fill = document.getElementById(`fill-${which}`);
    const pctLabel = document.getElementById(`pct-${which}`);
    let activeId = null;
    let startY = 0;

    const setVal = (norm) => {
      const clamped = Math.max(0, Math.min(1, norm));
      const byteVal = Math.round(clamped * 255);
      state[which] = byteVal;
      fill.style.height = `${Math.round(clamped * 100)}%`;
      pctLabel.textContent = clamped > 0.02 ? `${Math.round(clamped * 100)}%` : "";
      el.classList.toggle("active", clamped > 0.02);
    };

    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      el.setPointerCapture(e.pointerId);
      activeId = e.pointerId;
      startY = e.clientY;
      setVal(1.0);
    });

    el.addEventListener("pointermove", (e) => {
      if (e.pointerId !== activeId) return;
      if (Math.abs(e.clientY - startY) >= 6) {
        const rect = el.getBoundingClientRect();
        const norm = (e.clientY - rect.top) / rect.height;
        setVal(Math.max(0.15, Math.min(1.0, norm)));
      }
    });

    const release = (e) => {
      if (e.pointerId !== activeId) return;
      activeId = null;
      setVal(0);
    };
    el.addEventListener("pointerup", release);
    el.addEventListener("pointercancel", release);
  });

  // ---------- 8-Way Multi-Touch D-Pad ----------
  const dpad = document.getElementById("dpad");
  const dpadArms = {
    up: dpad.querySelector(".dpad-up"),
    down: dpad.querySelector(".dpad-down"),
    left: dpad.querySelector(".dpad-left"),
    right: dpad.querySelector(".dpad-right"),
  };
  let dpadPointer = null;

  function setDpad(u, d, l, r) {
    const bits = [[4, u, "up"], [5, d, "down"], [6, l, "left"], [7, r, "right"]];
    for (const [bit, on, name] of bits) {
      const m = (1 << bit) >>> 0;
      if (on) state.buttons |= m; else state.buttons &= ~m;
      dpadArms[name].classList.toggle("active", on);
    }
  }

  function updateDpadAt(clientX, clientY) {
    const rect = dpad.getBoundingClientRect();
    const dx = clientX - (rect.left + rect.width / 2);
    const dy = clientY - (rect.top + rect.height / 2);
    const dead = 12;
    setDpad(dy < -dead, dy > dead, dx < -dead, dx > dead);
  }

  dpad.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    dpad.setPointerCapture(e.pointerId);
    dpadPointer = e.pointerId;
    updateDpadAt(e.clientX, e.clientY);
  });
  dpad.addEventListener("pointermove", (e) => {
    if (e.pointerId === dpadPointer) updateDpadAt(e.clientX, e.clientY);
  });
  const releaseDpad = (e) => {
    if (e.pointerId === dpadPointer) {
      dpadPointer = null;
      setDpad(false, false, false, false);
    }
  };
  dpad.addEventListener("pointerup", releaseDpad);
  dpad.addEventListener("pointercancel", releaseDpad);

  // ---------- Analog Sticks ----------
  function bindStick(which) {
    const socket = document.getElementById(`stick-${which}`);
    const knob = document.getElementById(`knob-${which}`);
    let pointerId = null;

    const updateStick = (clientX, clientY) => {
      const rect = socket.getBoundingClientRect();
      const maxTravel = rect.width / 2 - 18;
      const dx = clientX - (rect.left + rect.width / 2);
      const dy = clientY - (rect.top + rect.height / 2);
      const dist = Math.hypot(dx, dy);
      const clamped = Math.min(dist, maxTravel);
      const angle = Math.atan2(dy, dx);
      const cx = dist > 0 ? Math.cos(angle) * clamped : 0;
      const cy = dist > 0 ? Math.sin(angle) * clamped : 0;

      knob.style.transform = `translate(${cx}px, ${cy}px)`;
      if (which === "left") {
        state.lx = cx / maxTravel;
        state.ly = -cy / maxTravel;
      } else {
        state.rx = cx / maxTravel;
        state.ry = -cy / maxTravel;
      }
    };

    socket.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      socket.setPointerCapture(e.pointerId);
      pointerId = e.pointerId;
      socket.classList.add("active");
      updateStick(e.clientX, e.clientY);
    });
    socket.addEventListener("pointermove", (e) => {
      if (e.pointerId === pointerId) updateStick(e.clientX, e.clientY);
    });
    const resetStick = (e) => {
      if (e.pointerId !== pointerId) return;
      pointerId = null;
      socket.classList.remove("active");
      knob.style.transform = "translate(0px, 0px)";
      if (which === "left") { state.lx = 0; state.ly = 0; }
      else { state.rx = 0; state.ry = 0; }
    };
    socket.addEventListener("pointerup", resetStick);
    socket.addEventListener("pointercancel", resetStick);
  }

  bindStick("left");
  bindStick("right");

  // ---------- Interactive Touchpad ----------
  let tpPointer = null;
  function updateTouchpad(clientX, clientY) {
    const rect = touchpad.getBoundingClientRect();
    const nx = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    const ny = Math.max(0, Math.min(1, (clientY - rect.top) / rect.height));
    state.touchActive = true;
    state.touchX = Math.round(nx * 255);
    state.touchY = Math.round(ny * 255);
    touchDot.style.display = "block";
    touchDot.style.left = `${nx * 100}%`;
    touchDot.style.top = `${ny * 100}%`;
  }

  touchpad.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    touchpad.setPointerCapture(e.pointerId);
    tpPointer = e.pointerId;
    updateTouchpad(e.clientX, e.clientY);
  });
  touchpad.addEventListener("pointermove", (e) => {
    if (e.pointerId === tpPointer) updateTouchpad(e.clientX, e.clientY);
  });
  const releaseTp = (e) => {
    if (e.pointerId === tpPointer) {
      tpPointer = null;
      state.touchActive = false;
      touchDot.style.display = "none";
    }
  };
  touchpad.addEventListener("pointerup", releaseTp);
  touchpad.addEventListener("pointercancel", releaseTp);

  // ---------- UI Controls & Settings ----------
  const rotateOverlay = document.getElementById("rotate-overlay");
  document.getElementById("dismiss-rotate-btn").addEventListener("click", () => {
    rotateOverlay.classList.add("dismissed");
  });

  const modal = document.getElementById("settings-modal");
  document.getElementById("settings-btn").addEventListener("click", () => modal.classList.remove("hidden"));
  document.getElementById("close-settings-btn").addEventListener("click", () => modal.classList.add("hidden"));
  document.getElementById("reconnect-btn").addEventListener("click", () => {
    try { ws && ws.close(); } catch (_) {}
    connectWS();
  });

  const audioBtn = document.getElementById("audio-haptic-btn");
  const toggleAudio = document.getElementById("toggle-audio-rumble");
  const syncAudioUI = () => {
    audioBtn.classList.toggle("active", state.useAudioRumble);
    audioBtn.textContent = state.useAudioRumble ? "🔊" : "🔇";
    toggleAudio.checked = state.useAudioRumble;
  };
  syncAudioUI();

  audioBtn.addEventListener("click", () => {
    state.useAudioRumble = !state.useAudioRumble;
    if (!state.useAudioRumble) audioRumble.apply(0, 0, false);
    syncAudioUI();
  });
  toggleAudio.addEventListener("change", () => {
    state.useAudioRumble = toggleAudio.checked;
    if (!state.useAudioRumble) audioRumble.apply(0, 0, false);
    syncAudioUI();
  });

  const toggleWebVib = document.getElementById("toggle-web-vibrate");
  toggleWebVib.addEventListener("change", () => {
    state.useWebVibrate = toggleWebVib.checked;
  });

  const dzRange = document.getElementById("deadzone-range");
  const dzVal = document.getElementById("deadzone-val");
  dzRange.addEventListener("input", () => {
    state.deadzone = Number(dzRange.value) / 100;
    dzVal.textContent = `${dzRange.value}%`;
  });

  document.getElementById("fullscreen-btn").addEventListener("click", () => {
    const el = document.documentElement;
    if (!document.fullscreenElement && el.requestFullscreen) {
      el.requestFullscreen().catch(() => {});
    } else if (document.fullscreenElement && document.exitFullscreen) {
      document.exitFullscreen().catch(() => {});
    }
  });
})();
