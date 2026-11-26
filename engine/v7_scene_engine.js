// V7.1 reusable scene renderer. Uses the approved Subject Zero rig and Lemo toon primitives.
// All scene selection, positions, timing, motion, text and camera are supplied by JSON.
const SHOTS=DATA.shots;
const eased=(t,a,b)=>ss(clamp((t-a)/Math.max(.001,b-a),0,1));
function sceneClock(o,t,s){
 push();translate(o.x,o.y);scale(o.scale??1);
 shape(ell(0,0,112,112),{fill:'#d7d2b7',lw:8});
 for(let j=0;j<12;j++){let a=j*Math.PI/6;stroke([[Math.sin(a)*83,-Math.cos(a)*83],[Math.sin(a)*99,-Math.cos(a)*99]],j%3?3:7,{line:'#43505c'});}
 let a=o.motion==='reverse'?-Math.max(0,t-s.action)*.7:o.motion==='stopped'?Math.min(0,t-s.action)*.9:0;
 stroke([[0,0],[Math.sin(a)*73,-Math.cos(a)*73]],5,{line:'#a03f4a'});stroke([[0,0],[0,-53]],9,{line:'#404756'});poly(ell(0,0,9,9),'#454655',3);pop();
}
function sceneBoard(o,t,s){
 push();translate(o.x,o.y);scale(o.scale??1);shape(rr(-350,-112,700,224,14),{fill:'#344252',lw:8});box(-320,-88,640,176,'#172b34',5);
 let on=o.motion!=='flicker'||t>=s.action;let visible=on&&(o.motion!=='flicker'||t>s.action+.5||Math.sin((t-s.action)*40)>-.35);
 if(visible){const lines=t>=s.action?(o.after??o.lines):o.lines;lines.forEach((v,i)=>text(v,0,-40+i*57,{font:'bold 40px Arial',fill:i===0?'#e1bd76':'#a9cfd3'}));}
 else{for(let i=0;i<7;i++)flat(rect(-290,-65+i*21,580,2),'#293e46');}
 pop();
}
function sceneTrain(o,t,s){
 const p=o.motion==='arrive'?eased(t,s.action,s.hit):1;
 push();translate(o.x+(1-p)*-1900,o.y);scale(o.scale??1);
 shape(rr(-700,-310,1430,330,65),{fill:'#657d88',lw:9,shade:()=>flat(rect(-760,-80,1520,190),'#3f5264')});
 box(-660,-114,1340,24,'#bd7a58',4);
 for(const x of [-540,-320,290,510]){shape(rr(x-90,-273,178,128,13),{fill:'#25394b',lw:6});stroke([[x-72,-251],[x+32,-251]],5,{line:'#79919c'});}
 const d=o.motion==='open'?eased(t,s.action,Math.min(s.hit,s.action+1.0)):o.open?1:0;
 shape(rr(-123,-283,246,303,12),{fill:'#1a2636',lw:6});
 if(d>.01){poly([[-109,-7],[109,-7],[130,35],[-130,35]],'#a6a5a1',5);}
 for(const side of [-1,1]){push();translate(side*d*115,0);box(side<0?-120:0,-282,120,302,'#6d8590',5);shape(rr(side<0?-99:21,-251,78,112,8),{fill:'#293c4e',lw:4});pop();}
 for(const x of [-630,640]){shape(ell(x,-52,27,20),{fill:'#e7cf88',lw:4});}
 pop();
}
function sceneActor(o,t,s){
 const p=eased(t,s.start,s.end),a=eased(t,s.action,s.hit),q=Math.floor(t*12)/12;
 let x=o.x,y=o.y,z=o.scale??1,step=0,bob=2*Math.sin(q*5),lean=0,up=0,shock=0,tilt=0,right=[20,85],left=[-10,86],look=o.look??1;
 const motion=o.motion??'idle';const delay=o.delay??0;
 const at=eased(t,s.action+delay,s.hit+delay);
 if(motion==='walk'||motion==='enter'||motion==='recoil'){
   const k=eased(t,s.start+(s.end-s.start)*(o.begin??.08),s.start+(s.end-s.start)*(o.finish??.88));
   x=lerp(x,o.to_x??x,k);y=lerp(y,o.to_y??y,k);z=lerp(z,o.to_scale??z,k);
   step=22*Math.sin(q*20)*Math.sin(Math.PI*k);bob=6*Math.abs(Math.sin(q*20))*Math.sin(Math.PI*k);lean=motion==='recoil'?-.15*Math.sin(Math.PI*k):.08*Math.sin(Math.PI*k);shock=motion==='recoil'?.8*a:.12;
 }
 if(motion==='look_up'){up=.85*at;tilt=-.22*at;shock=.65*at;}
 if(motion==='raise'){right=[20+45*at,85-125*at];tilt=-.1*at;shock=.35*at;}
 if(motion==='point'){right=[20+105*at,85-95*at];shock=.45*at;}
 if(motion==='startle'){shock=.9*at;lean=-.18*at;left=[-10-35*at,86-55*at];right=[20+35*at,85-55*at];}
 if(o.visible_after==='action'&&t<s.action+(o.visible_delay??0))return;
 zero({x,y,s:z,step,bob,lean,tilt,look,up,shock,left,right,fist:false});
}
const drawObjects={clock:sceneClock,board:sceneBoard,train:sceneTrain};
window.DUR=DUR;
window.render=function(t){
 frame(t,{amp:1.3});S.lwScale=1;g.fillStyle='#263449';g.fillRect(0,0,1080,1920);
 const s=SHOTS.find(v=>t>=v.start&&t<v.end)??SHOTS[SHOTS.length-1];
 const p=eased(t,s.start,s.end),c=s.camera;let from=c.from,to=c.to??from;
 push();translate(540,910);scale(lerp(from[2],to[2],p));translate(-lerp(from[0],to[0],p),-lerp(from[1],to[1],p));
 station();
 for(const o of s.objects)drawObjects[o.type](o,t,s);
 for(const o of s.actors)sceneActor(o,t,s);
 pop();
};
