// ==UserScript==
// @name         Dota Overlay Web Music Bridge (VK + Яндекс Музыка)
// @namespace    https://github.com/pisun7175-bit/dota2-music-overlay
// @version      1.2.0
// @description  Полная интеграция ВК Музыки и Яндекс Музыки в браузере с Windows SMTC и игровым оверлеем Dota Overlay (название, артист, HD обложка, пауза, переключение, перемотка)
// @match        *://vk.com/*
// @match        *://*.vk.com/*
// @match        *://vk.ru/*
// @match        *://*.vk.ru/*
// @match        *://music.yandex.ru/*
// @match        *://music.yandex.kz/*
// @match        *://music.yandex.by/*
// @match        *://music.yandex.com/*
// @run-at       document-idle
// @grant        none
// ==/UserScript==

(function () {
  "use strict";
  if (!("mediaSession" in navigator)) return;

  function injectPageBridge() {
    const code = `
      (function() {
        if (window.__dotaMusicBridgeActive) return;
        window.__dotaMusicBridgeActive = true;
        const isYandex = location.hostname.includes("yandex.");

        function decodeHtml(str) {
          if (!str) return "";
          const t = document.createElement("textarea");
          t.innerHTML = String(str);
          return t.value.trim();
        }

        function readYandexState() {
          const ext = window.externalAPI;
          if (ext && typeof ext.getCurrentTrack === "function") {
            const tr = ext.getCurrentTrack();
            if (tr) {
              const title = tr.title || "";
              const artist = Array.isArray(tr.artists) ? tr.artists.map(a => a.title).filter(Boolean).join(", ") : "";
              const dur = Number(tr.duration || 0) || 0;
              const prog = typeof ext.getProgress === "function" ? ext.getProgress() : null;
              const pos = prog ? (Number(prog.position) || 0) : 0;
              const playing = typeof ext.isPlaying === "function" ? !!ext.isPlaying() : true;
              let cover = tr.cover ? ("https://" + String(tr.cover).replace("%%", "400x400")) : "";
              if (title || artist) {
                return { kind: "ym", ext, title, artist, dur, pos, playing, cover };
              }
            }
          }
          // Яндекс Музыка v5 Next.js PlayerBar DOM
          const tEl = document.querySelector("[class*='Meta_title'], .track__title");
          const aEl = document.querySelector("[class*='Meta_artist'], [class*='Meta_artists'], .track__artists");
          if (tEl && tEl.textContent.trim()) {
            const title = tEl.textContent.trim();
            const artist = aEl ? aEl.textContent.trim() : "Яндекс Музыка";
            const img = document.querySelector("[class*='PlayerBar'] img, .entity-cover__image");
            const cover = (img && img.src && img.src.startsWith("http")) ? img.src : "";
            return { kind: "ym", ext: null, title, artist, dur: 0, pos: 0, playing: true, cover };
          }
          return null;
        }

        function pickBestVkCover(audioObj) {
          try {
            if (audioObj && typeof audioObj === "object") {
              const raw = audioObj[14] || audioObj.coverUrl_p || audioObj.coverUrl || "";
              if (typeof raw === "string" && raw.includes("http")) {
                const urls = raw.split(",").map(s => s.trim()).filter(Boolean);
                if (urls.length) return urls[urls.length - 1];
              }
            }
          } catch (e) {}
          const selectors = [
            ".AudioPlayerBlock__cover img",
            "[class*='AudioPlayer'] img",
            ".audio_page_player__cover",
            ".top_audio_player_img"
          ];
          for (const sel of selectors) {
            const el = document.querySelector(sel);
            if (!el) continue;
            if (el.src && el.src.startsWith("http")) return el.src;
            const bg = getComputedStyle(el).backgroundImage || "";
            const m = bg.match(/url\\(["']?(https?:\\/\\/[^"')]+)["']?\\)/);
            if (m) return m[1];
          }
          return "";
        }

        function readVkState() {
          const ap = window.getAudioPlayer ? window.getAudioPlayer() : window.ap;
          if (ap && typeof ap.getCurrentAudio === "function") {
            const cur = ap.getCurrentAudio();
            if (cur) {
              const title = decodeHtml(cur[3] || cur.title || "");
              const artist = decodeHtml(cur[4] || cur.performer || "");
              const dur = Number(cur[5] || cur.duration || 0) || 0;
              let pos = 0;
              if (typeof ap.getCurrentProgress === "function") {
                pos = (Number(ap.getCurrentProgress()) || 0) * dur;
              }
              const playing = typeof ap.isPlaying === "function" ? !!ap.isPlaying() : true;
              const cover = pickBestVkCover(cur);
              if (title || artist) {
                return { kind: "vk", ap, title, artist, dur, pos, playing, cover };
              }
            }
          }
          const topTitle = document.querySelector(".top_audio_player_title");
          if (topTitle && topTitle.textContent.trim()) {
            const raw = topTitle.textContent.trim();
            const parts = raw.split(/\\s+[—–-]\\s+/);
            const artist = parts.length > 1 ? parts[0].trim() : "ВК Музыка";
            const title = parts.length > 1 ? parts.slice(1).join(" — ").trim() : raw;
            const playing = document.querySelector("#top_audio_player")?.classList.contains("top_audio_player_playing") ?? true;
            return { kind: "vk", ap: null, title, artist, dur: 0, pos: 0, playing, cover: pickBestVkCover(null) };
          }
          return null;
        }

        function clickFallback(candidates) {
          for (const sel of candidates) {
            const btn = document.querySelector(sel);
            if (btn) { btn.click(); return true; }
          }
          return false;
        }

        function bindHandlers() {
          const acts = {
            play: () => {
              if (isYandex) {
                if (window.externalAPI && window.externalAPI.togglePause) window.externalAPI.togglePause(false);
                else clickFallback(["[aria-label*='Воспроизведение']", ".player-controls__btn_play"]);
              } else {
                const ap = window.getAudioPlayer ? window.getAudioPlayer() : window.ap;
                if (ap && ap.play) ap.play();
                else clickFallback([".top_audio_player_play", ".audio_page_player_play"]);
              }
            },
            pause: () => {
              if (isYandex) {
                if (window.externalAPI && window.externalAPI.togglePause) window.externalAPI.togglePause(true);
                else clickFallback(["[aria-label*='Пауза']", ".player-controls__btn_pause"]);
              } else {
                const ap = window.getAudioPlayer ? window.getAudioPlayer() : window.ap;
                if (ap && ap.pause) ap.pause();
                else clickFallback([".top_audio_player_play", ".audio_page_player_play"]);
              }
            },
            previoustrack: () => {
              if (isYandex) {
                if (window.externalAPI && window.externalAPI.prev) window.externalAPI.prev();
                else clickFallback(["[aria-label*='Предыдущий']", ".player-controls__btn_prev"]);
              } else {
                const ap = window.getAudioPlayer ? window.getAudioPlayer() : window.ap;
                if (ap && ap.playPrev) ap.playPrev();
                else clickFallback([".top_audio_player_prev", ".audio_page_player_prev"]);
              }
            },
            nexttrack: () => {
              if (isYandex) {
                if (window.externalAPI && window.externalAPI.next) window.externalAPI.next();
                else clickFallback(["[aria-label*='Следующий']", ".player-controls__btn_next"]);
              } else {
                const ap = window.getAudioPlayer ? window.getAudioPlayer() : window.ap;
                if (ap && ap.playNext) ap.playNext();
                else clickFallback([".top_audio_player_next", ".audio_page_player_next"]);
              }
            },
            seekto: (details) => {
              if (typeof details.seekTime !== "number") return;
              if (isYandex && window.externalAPI && window.externalAPI.setPosition) {
                window.externalAPI.setPosition(details.seekTime);
              } else {
                const ap = window.getAudioPlayer ? window.getAudioPlayer() : window.ap;
                const st = readVkState();
                if (ap && ap.seek && st && st.dur > 0) {
                  ap.seek(Math.max(0, Math.min(1, details.seekTime / st.dur)));
                }
              }
            }
          };
          for (const [name, fn] of Object.entries(acts)) {
            try { navigator.mediaSession.setActionHandler(name, fn); } catch (e) {}
          }
        }

        let lastKey = "";
        bindHandlers();

        setInterval(() => {
          try {
            const st = isYandex ? readYandexState() : readVkState();
            if (!st) return;
            const key = st.title + "|" + st.artist + "|" + st.cover;
            if (key !== lastKey) {
              lastKey = key;
              const artwork = st.cover ? [{ src: st.cover, sizes: "400x400", type: "image/jpeg" }] : [];
              navigator.mediaSession.metadata = new MediaMetadata({
                title: st.title || "Без названия",
                artist: st.artist || (isYandex ? "Яндекс Музыка" : "ВК Музыка"),
                album: isYandex ? "Яндекс Музыка" : "ВК Музыка",
                artwork
              });
              bindHandlers();
            }
            navigator.mediaSession.playbackState = st.playing ? "playing" : "paused";
            if (st.dur > 0 && navigator.mediaSession.setPositionState) {
              navigator.mediaSession.setPositionState({
                duration: st.dur,
                playbackRate: 1.0,
                position: Math.max(0, Math.min(st.dur, st.pos))
              });
            }
          } catch (e) {}
        }, 700);
      })();
    `;
    const s = document.createElement("script");
    s.textContent = code;
    (document.head || document.documentElement).appendChild(s);
    s.remove();
  }

  injectPageBridge();
})();
