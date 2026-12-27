export class DrawingBoard {
  constructor(canvas, strokes, onChange, onError = () => {}) {
    this.canvas=canvas; this.ctx=canvas.getContext('2d'); this.strokes=structuredClone(strokes);
    this.redoStack=[]; this.onChange=onChange; this.tool='pen'; this.color='#355e47'; this.width=3; this.current=null;
    canvas.addEventListener('pointerdown',e=>{
      if(e.button!==0 || this.current) return;
      canvas.setPointerCapture(e.pointerId);
      this.current={tool:this.tool,color:this.color,width:this.width,points:[this.point(e)]};this.draw();
    });
    canvas.addEventListener('pointermove',e=>{
      if(!this.current) return;
      if(this.current.tool==='pen') { if(this.current.points.length<20000) this.current.points.push(this.point(e)); }
      else this.current.points[1]=this.point(e);
      this.draw();
    });
    const finish=()=>{
      if(!this.current)return;
      const next=[...this.strokes,this.current];this.current=null;
      if(next.length>2000 || JSON.stringify(next).length>2_000_000){this.draw();onError('Drawing limit reached. Export a PNG, then clear the board to continue.');return;}
      this.strokes=next;this.redoStack=[];this.changed();
    };
    canvas.addEventListener('pointerup',finish);
    canvas.addEventListener('pointercancel',()=>{this.current=null;this.draw();});
    this.draw();
  }
  point(e){const r=this.canvas.getBoundingClientRect();return [Math.max(0,Math.min(1200,(e.clientX-r.left)*1200/r.width)),Math.max(0,Math.min(750,(e.clientY-r.top)*750/r.height))];}
  changed(){this.draw();this.onChange(structuredClone(this.strokes));}
  undo(){if(this.strokes.length){this.redoStack.push(this.strokes.pop());this.changed();}}
  redo(){if(this.redoStack.length){this.strokes.push(this.redoStack.pop());this.changed();}}
  clear(){if(this.strokes.length){this.redoStack=[];this.strokes=[];this.changed();}}
  load(strokes){this.strokes=structuredClone(strokes);this.redoStack=[];this.current=null;this.draw();}
  draw(){
    const c=this.ctx;c.clearRect(0,0,1200,750);
    for(const s of [...this.strokes,...(this.current?[this.current]:[])]){
      c.strokeStyle=s.color;c.fillStyle=s.color;c.lineWidth=s.width;c.lineCap='round';c.lineJoin='round';c.beginPath();
      const [x,y]=s.points[0], [ex,ey]=s.points.at(-1);
      if(s.tool==='pen' || s.tool==='line'){
        if(s.points.length===1){c.arc(x,y,s.width/2,0,Math.PI*2);c.fill();continue;}
        c.moveTo(x,y);for(const p of s.points.slice(1))c.lineTo(...p);
      }else if(s.tool==='rect') c.rect(x,y,ex-x,ey-y);
      else c.ellipse((x+ex)/2,(y+ey)/2,Math.abs(ex-x)/2,Math.abs(ey-y)/2,0,0,Math.PI*2);
      c.stroke();
    }
  }
  exportPNG(callback){
    const out=document.createElement('canvas');out.width=1200;out.height=750;
    const c=out.getContext('2d');c.fillStyle='#ffffff';c.fillRect(0,0,1200,750);c.drawImage(this.canvas,0,0);out.toBlob(callback,'image/png');
  }
}
