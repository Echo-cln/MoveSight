/* Real training uses the device's local Mandarin synthesizer. */
(() => {
  'use strict';
  const synth=window.speechSynthesis;
  let current=null;

  function finish(job,status,reason) {
    if(current!==job)return;
    current=null;
    clearTimeout(job.timer);
    job.callbacks.end?.(status,reason);
  }

  function cancel() {
    if(!current)return;
    const job=current;
    finish(job,'cancelled','PLAYBACK_CANCELLED');
    job.stop();
  }

  function began(job) {
    if(current!==job||job.started)return;
    job.started=true;
    clearTimeout(job.timer);
    job.timer=setTimeout(()=>{finish(job,'failed','PLAYBACK_TIMEOUT');job.stop();},12000);
    job.callbacks.start?.();
  }

  function play(text,callbacks={},cueId) {
    const voices=synth?.getVoices().filter(voice=>voice.localService&&/^zh(?:-|$)/i.test(voice.lang))||[];
    const voice=voices.find(item=>item.lang.toLowerCase()==='zh-cn')||voices[0];
    cancel();
    const job={callbacks,started:false,timer:null,stop:()=>{}};
    current=job;
    const onend=()=>finish(job,job.started?'completed':'failed',job.started?undefined:'PLAYBACK_NOT_STARTED');
    job.timer=setTimeout(()=>{finish(job,'failed','PLAYBACK_NOT_STARTED');job.stop();},2400);
    if(voice&&window.SpeechSynthesisUtterance){
      const utterance=new SpeechSynthesisUtterance(text);
      job.utterance=utterance;
      job.stop=()=>synth.cancel();
      utterance.voice=voice;
      utterance.lang=voice.lang;
      utterance.onstart=()=>began(job);
      utterance.onend=onend;
      utterance.onerror=event=>finish(job,'failed',event.error||'PLAYBACK_FAILED');
      try { synth.speak(utterance); }
      catch { finish(job,'failed','PLAYBACK_FAILED'); }
    }else if(cueId){
      const audio=new Audio(`/api/voice/${encodeURIComponent(cueId)}.wav`);
      job.stop=()=>{audio.pause();audio.removeAttribute('src');audio.load();};
      audio.onplaying=()=>began(job);
      audio.onended=onend;
      audio.onerror=()=>finish(job,'failed','LOCAL_VOICE_UNAVAILABLE');
      audio.play().catch(()=>finish(job,'failed','PLAYBACK_FAILED'));
    }else{
      finish(job,'failed','LOCAL_VOICE_UNAVAILABLE');
    }
  }

  // Some browsers load their voice inventory only after the first request.
  synth?.getVoices();
  window.MoveSightVoice={play,cancel,get busy(){return current!==null;}};
})();
