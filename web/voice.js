/* Reuse the audio element for the session so mobile browsers can play coaching cues. */
(() => {
  'use strict';
  const synth=window.speechSynthesis;
  const audio=new Audio();
  audio.preload='none';
  const voiceRoot=new URL('assets/voice/',document.currentScript.src);
  const serverCues=new Set(["framing-NO_PERSON", "framing-OUT_OF_FRAME", "framing-LOW_LIGHT", "framing-SMALL_SUBJECT", "framing-LOW_VISIBILITY", "framing-UNSUPPORTED_VIEW", "attempt-range-squat", "attempt-range-pushup", "attempt-too-fast", "attempt-timeout", "attempt-tracking-gap", "squat_depth_next_v1", "correction-squat_depth_next_v1", "pushup_range_next_v1", "correction-pushup_range_next_v1", "pushup_alignment_v1", "correction-pushup_alignment_v1", "squat_torso_v1", "correction-squat_torso_v1", "squat_knees_v1", "correction-squat_knees_v1", "squat_symmetry_v1", "correction-squat_symmetry_v1"]);
  let current=null;

  function finish(job,status,reason){
    if(current!==job)return;
    current=null;
    clearTimeout(job.timer);
    job.callbacks.end?.(status,reason);
  }
  function cancel(){
    if(!current)return;
    const job=current;
    finish(job,'cancelled','PLAYBACK_CANCELLED');
    job.stop();
  }
  function began(job){
    if(current!==job||job.started)return;
    job.started=true;
    clearTimeout(job.timer);
    job.timer=setTimeout(()=>{finish(job,'failed','PLAYBACK_TIMEOUT');job.stop()},12000);
    job.callbacks.start?.();
  }
  function clearAudio(){
    audio.onplaying=audio.onended=audio.onerror=null;
    audio.pause();
  }
  function audioFile(cue){
    if(cue==='voice_test')return 'voice_test';
    if(cue?.startsWith('browser_'))return cue.slice('browser_'.length);
    return serverCues.has(cue)?'server_'+cue.toLowerCase():'';
  }
  function play(text,callbacks={},cue){
    cancel();
    const job={callbacks,started:false,timer:null,stop:()=>{}};
    current=job;
    const ended=()=>finish(job,job.started?'completed':'failed',job.started?undefined:'PLAYBACK_NOT_STARTED');
    job.timer=setTimeout(()=>{finish(job,'failed','PLAYBACK_NOT_STARTED');job.stop()},3600);
    function speak(){
      if(current!==job)return;
      const voices=synth?.getVoices().filter(v=>v.localService&&/^zh(?:-|$)/i.test(v.lang))||[];
      const voice=voices.find(v=>v.lang.toLowerCase()==='zh-cn')||voices[0];
      if(!voice||!window.SpeechSynthesisUtterance){
        finish(job,'failed','LOCAL_VOICE_UNAVAILABLE');
        return;
      }
      const utterance=new SpeechSynthesisUtterance(text);
      job.utterance=utterance;
      job.stop=()=>synth.cancel();
      utterance.voice=voice;
      utterance.lang=voice.lang;
      utterance.onstart=()=>began(job);
      utterance.onend=ended;
      utterance.onerror=event=>finish(job,'failed',event.error||'PLAYBACK_FAILED');
      try{synth.speak(utterance)}catch{finish(job,'failed','PLAYBACK_FAILED')}
    }
    const clip=audioFile(cue);
    if(!clip){speak();return}
    let fallbackUsed=false;
    function fallback(){
      if(current!==job||fallbackUsed)return;
      fallbackUsed=true;
      clearAudio();
      speak();
    }
    audio.onplaying=()=>began(job);
    audio.onended=ended;
    audio.onerror=fallback;
    job.stop=clearAudio;
    audio.src=new URL(encodeURIComponent(clip)+'.mp3',voiceRoot).href;
    audio.play().catch(fallback);
  }
  synth?.getVoices();
  window.MoveSightVoice={play,cancel,get busy(){return current!==null}};
})();
