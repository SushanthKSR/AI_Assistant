/** Browser speech recognition. No audio recording, uploads, or automatic sending. */
const ERRORS = {
  'not-allowed': 'Microphone access was denied. Allow the microphone for this page in your browser and operating-system settings, then try again.',
  'service-not-allowed': 'This browser cannot use its speech service. Try opening the workspace in Chrome with speech recognition enabled.',
  'audio-capture': 'No microphone is available. Check the input device and system microphone permissions.',
  'network': 'The browser speech service could not connect. Check your connection or try Chrome; typed prompts still work.',
  'no-speech': 'No speech was detected. Try again and speak after the Listening indicator appears.',
  'language-not-supported': 'This speech service does not support the selected language. Choose another language.',
  'aborted': 'Dictation was interrupted. Your existing prompt has not changed.',
};
export function appendTranscript(draft, transcript, limit=30000) {
  const base=draft.trimEnd(), speech=transcript.trim();
  const value=speech?(base?base+'\n'+speech:speech):draft;
  if(value.length>limit)throw new Error('The transcript would exceed the prompt limit. Shorten your prompt and try again.');
  return value;
}

export class VoiceInput {
  constructor({createRecognition, onState=()=>{}, onTranscript=()=>{}, onComplete=()=>{},
    onError=()=>{}, schedule=setTimeout, unschedule=clearTimeout, maxDuration=60000,
    startupTimeout=20000, stopTimeout=3000}) {
    Object.assign(this,{createRecognition,onState,onTranscript,onComplete,onError,schedule,unschedule,maxDuration,startupTimeout,stopTimeout});
    this.state='idle';this.recognition=null;this.generation=0;this.finalText='';this.timers=[];
  }
  get active(){return this.state!=='idle';}
  emit(state){this.state=state;this.onState(state);}
  timer(fn,ms){const id=this.schedule(fn,ms);this.timers.push(id);return id;}
  clearTimers(){this.timers.forEach(id=>this.unschedule(id));this.timers=[];}
  start(language='en-IN') {
    if(this.active)return false;
    if(!this.createRecognition){this.onError('Voice input is not supported in this browser. Open this workspace in Chrome with speech recognition support, or type your prompt.');return false;}
    const token=++this.generation;this.finalText='';this.onTranscript('','');
    let rec;
    try{rec=this.createRecognition();}catch{this.onError('The browser could not initialize speech recognition. Try another supported browser.');return false;}
    this.recognition=rec;rec.lang=language;rec.continuous=true;rec.interimResults=true;rec.maxAlternatives=1;
    const valid=()=>token===this.generation && this.recognition===rec;
    rec.onstart=()=>{
      if(!valid())return;
      if(this.state==='stopping'){try{rec.stop();}catch{}return;}
      this.clearTimers();this.emit('listening');
      this.timer(()=>{if(valid())this.stop();},this.maxDuration);
    };
    rec.onresult=event=>{
      if(!valid())return;
      const final=[],interim=[];
      // Results are cumulative. Rebuild instead of appending to avoid duplicates.
      for(let i=0;i<event.results.length;i++){
        const result=event.results[i], text=result[0]?.transcript?.trim();
        if(text)(result.isFinal?final:interim).push(text);
      }
      this.finalText=final.join(' ');this.onTranscript(this.finalText,interim.join(' '));
    };
    rec.onerror=event=>{
      if(!valid())return;
      // An error never commits partial speech to the prompt.
      this.finish(false);this.onError(ERRORS[event.error]||'Speech recognition failed. Try again or type your prompt.');
    };
    rec.onend=()=>{if(valid())this.finish(true);};
    this.emit('starting');
    this.timer(()=>{if(valid()){this.finish(false);this.onError('The microphone did not start. Check browser permission and try again.');}},this.startupTimeout);
    try{rec.start();return true;}catch{this.finish(false);this.onError('The microphone could not start. Check browser permission and try again.');return false;}
  }
  stop(){
    if(!this.active || this.state==='stopping')return;
    this.clearTimers();this.emit('stopping');
    const token=this.generation;
    this.timer(()=>{if(token===this.generation)this.finish(true);},this.stopTimeout);
    try{this.recognition.stop();}catch{this.finish(true);}
  }
  cancel(){if(this.active)this.finish(false);}
  finish(commit){
    const rec=this.recognition, text=this.finalText;this.generation++;this.clearTimers();
    this.recognition=null;this.finalText='';
    if(rec){rec.onstart=null;rec.onresult=null;rec.onerror=null;rec.onend=null;try{rec.abort();}catch{}}
    this.emit('idle');this.onTranscript('','');
    if(commit){if(text.trim())this.onComplete(text);else this.onError('No final transcript was received. Try again; your existing prompt is unchanged.');}
  }
}
