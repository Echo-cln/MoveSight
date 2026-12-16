/* Reuse the audio element for the session so mobile browsers can play coaching cues. */
(() => {
  'use strict';
  const synth = window.speechSynthesis;
  const audio = new Audio();
  audio.preload = 'none';
  const scriptUrl = new URL(document.currentScript.src || document.currentScript.dataset.source, document.baseURI);
  const voiceRoot = new URL('assets/voice/', scriptUrl);
  const embeddedAudio = document.getElementById('embedded-audio');
  const serverCues = new Set(["framing-NO_PERSON", "framing-OUT_OF_FRAME", "framing-LOW_LIGHT", "framing-SMALL_SUBJECT", "framing-LOW_VISIBILITY", "framing-UNSUPPORTED_VIEW", "attempt-range-squat", "attempt-range-pushup", "attempt-too-fast", "attempt-timeout", "attempt-tracking-gap", "squat_depth_next_v1", "correction-squat_depth_next_v1", "pushup_range_next_v1", "correction-pushup_range_next_v1", "pushup_alignment_v1", "correction-pushup_alignment_v1", "squat_torso_v1", "correction-squat_torso_v1", "squat_knees_v1", "correction-squat_knees_v1", "squat_symmetry_v1", "correction-squat_symmetry_v1"]);
  let current = null;

  function finish(job, status, reason) {
    if (current !== job) return;
    current = null;
    clearTimeout(job.timer);
    job.callbacks.end?.(status, reason);
  }

  function cancel() {
    if (!current) return;
    const job = current;
    finish(job, 'cancelled', 'PLAYBACK_CANCELLED');
    job.stop();
  }

  function began(job) {
    if (current !== job || job.started) return;
    job.started = true;
    clearTimeout(job.timer);
    job.timer = setTimeout(() => {
      finish(job, 'failed', 'PLAYBACK_TIMEOUT');
      job.stop()
    }, 12000);
    job.callbacks.start?.();
  }

  function clearAudio() {
    audio.onplaying = audio.onended = audio.onerror = null;
    audio.pause();
  }

  function audioFile(cue) {
    if (cue === 'voice_test') return 'voice_test';
    if (cue?.startsWith('browser_')) {
      const id = cue.slice('browser_'.length);
      if(!/^[a-z_]+$/i.test(id))return '';
      return id;
    }
    return serverCues.has(cue) ? 'server_' + cue.toLowerCase() : '';
  }

  function play(text, callbacks = {}, cue) {
    cancel();
    const job = {
      callbacks,
      started: false,
      timer: null,
      stop: () => {}
    };
    current = job;
    const ended = () => finish(job, job.started ? 'completed' : 'failed', job.started ? undefined : 'PLAYBACK_NOT_STARTED');
    job.timer = setTimeout(() => {
      finish(job, 'failed', 'PLAYBACK_NOT_STARTED');
      job.stop()
    }, 3600);

    function speak() {
      if (current !== job) return;
      const voices = synth?.getVoices().filter(v => v.localService && /^zh(?:-|$)/i.test(v.lang)) || [];
      const femaleMandarin = /xiaoxiao|xiaoyi|huihui|yaoyao|ting[ -]?ting|晓晓|晓伊|慧慧|瑶瑶|婷婷|female/i;
      const voice = voices.find(v => v.lang.toLowerCase() === 'zh-cn' && femaleMandarin.test(v.name)) || voices.find(v => v.lang.toLowerCase() === 'zh-cn') || voices[0];
      if (!voice || !window.SpeechSynthesisUtterance) {
        finish(job, 'failed', 'LOCAL_VOICE_UNAVAILABLE');
        return;
      }
      const utterance = new SpeechSynthesisUtterance(text);
      job.utterance = utterance;
      job.stop = () => synth.cancel();
      utterance.voice = voice;
      utterance.lang = voice.lang;
      utterance.rate = 1.14;
      utterance.onstart = () => began(job);
      utterance.onend = ended;
      utterance.onerror = event => finish(job, 'failed', event.error || 'PLAYBACK_FAILED');
      try {
        synth.speak(utterance)
      } catch {
        finish(job, 'failed', 'PLAYBACK_FAILED')
      }
    }
    const clip = audioFile(cue);
    if (!clip) {
      speak();
      return
    }
    let fallbackUsed = false;

    function fallback() {
      if (current !== job || fallbackUsed) return;
      fallbackUsed = true;
      clearAudio();
      speak();
    }
    audio.onplaying = () => began(job);
    audio.onended = ended;
    audio.onerror = fallback;
    job.stop = clearAudio;
    const original = ['voice_test','training_start','person','framing','start','squat_depth','squat_knee','pushup_depth','squat_tempo','pushup_tempo','pushup_alignment','complete','group_complete','session_complete'];
    const source = new URL(encodeURIComponent(clip) + (original.includes(clip)||clip.startsWith('server_')?'.mp3':'.wav'),voiceRoot);
    const version = scriptUrl.searchParams.get('v');
    if (version) source.searchParams.set('v', version);
    const embeddedClip = embeddedAudio?.content.querySelector('[data-clip="' + clip + '"]');
    audio.src = embeddedClip?.getAttribute('href') ?? source.href;
    audio.play().catch(fallback);
  }
  synth?.getVoices();
  window.MoveSightVoice = {
    play,
    cancel,
    get busy() {
      return current !== null
    }
  };
})();
