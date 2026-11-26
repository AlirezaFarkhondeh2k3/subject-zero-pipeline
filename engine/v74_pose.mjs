// V7.4B1: deterministic world-space pose/contact solver. No browser, network or I/O.
// Compile once per shot; sampleShot is a pure seek API. All times are integer frames.
const mix=(a,b,t)=>a+(b-a)*t, clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x));
const ease=t=>{t=clamp(t);return t*t*(3-2*t);};
const plus=(a,b)=>[a[0]+b[0],a[1]+b[1]], minus=(a,b)=>[a[0]-b[0],a[1]-b[1]], mul=(a,k)=>[a[0]*k,a[1]*k];
const blend=(a,b,t)=>[mix(a[0],b[0],t),mix(a[1],b[1],t)], length=a=>Math.hypot(...a), rot=(a,r)=>[a[0]*Math.cos(r)-a[1]*Math.sin(r),a[0]*Math.sin(r)+a[1]*Math.cos(r)];
const xy=a=>[a.x,a.y], hands=['left','right'], side=h=>h==='left'?-1:1;
const order=(a,b)=>a.id<b.id?-1:a.id>b.id?1:0;
const reactions={neutral:[0,0,0,0],uneasy:[-.07,.08,.35,.13],startled:[-.16,-.16,.85,.35],determined:[.09,-.08,.15,.12]};
export class PoseError extends Error {
 constructor(code,pointer,message,frame,entities=[]){super(`${code} ${pointer}: ${message} (frame ${frame})`);Object.assign(this,{code,pointer,message,frame,entities});}
}
const fail=(ok,code,e,message,f,ids=[])=>{if(!ok)throw new PoseError(code,e?.pointer??'/scenes',message,f,ids);};
function actorInit(a){return {...a,scale:a.scale??1,angle:0,bob:0,lean:0,tilt:0,shock:0,up:0,look:a.look??1,react:reactions[a.reaction??'neutral'].slice(),reaction:a.reaction??'neutral',seat:null,fallen:false,held:{left:null,right:null},body:null,reach:{left:null,right:null},reactionMove:null,carry:{left:null,right:null},feet:{},hands:{},standingAt:xy(a),gaze:null};}
function propInit(o){return {...o,scale:o.scale??1,angle:0,layer:o.layer??'depth',owner:null,hand:null,offsetAngle:0,drop:null,state:{open:o.open??false,active:false},occupied:null};}
function rootWorld(a,p){return plus(xy(a),rot(mul(p,a.scale),a.angle));}
function rootLocal(a,p){return mul(rot(minus(p,xy(a)),-a.angle),1/a.scale);}
export function handWorld(a,p){return rootWorld(a,plus([0,a.bob],rot(p,a.lean)));}
export function handLocal(a,p){return rot(minus(rootLocal(a,p),[0,a.bob]),-a.lean);}
export function socket(o,anchor){return plus(xy(o),rot(mul(anchor,o.scale),o.angle));}
function naturalHand(a,h){const s=side(h),r=a.react[3];return [s*(55+18+45*r),-214+85-55*r];}
const neutralFoot=(pos,h,scale)=>plus(pos,[side(h)*31*scale,-18*scale]);
// Distance-indexed alternating swing intervals. Every inactive stance foot is fixed.
function gaitPlan(a,to,kind,catalog){
 const from=xy(a),distance=length(minus(to,from)),stride=catalog.actor.gait[kind].stride*a.scale;
 const n=Math.max(2,Math.ceil(distance/stride)+1),steps=[];
 const positions=Object.fromEntries(hands.map(h=>[h,neutralFoot(from,h,a.scale)]));
 for(let i=0;i<n;i++){
  const h=i%2?'left':'right',progress=i>=n-2?1:(i+1)/(n-1),end=neutralFoot(blend(from,to,progress),h,a.scale);
  steps.push({h,start:positions[h],end});positions[h]=end;
 }
 return {steps,distance,from,to,lift:catalog.actor.gait[kind].lift*a.scale};
}
function gaitSample(plan,p,scale){
 const n=plan.steps.length,phase=clamp(p)*n,k=Math.min(n-1,Math.floor(phase)),u=clamp(phase-k);
 const feet=Object.fromEntries(hands.map(h=>[h,{world:neutralFoot(plan.from,h,scale),planted:true}]));
 for(let i=0;i<k;i++){const st=plan.steps[i];feet[st.h]={world:st.end.slice(),planted:true};}
 const st=plan.steps[k],w=blend(st.start,st.end,ease(u));w[1]-=plan.lift*Math.sin(Math.PI*u);
 feet[st.h]={world:w,planted:u<1e-9||u>1-1e-9};return feet;
}
function progress(e,f){return clamp((f-e.at_frame)/Math.max(1,e.until_frame-e.at_frame));}
function snapshot(a){return {id:a.id,x:a.x,y:a.y,scale:a.scale,angle:a.angle,bob:a.bob,lean:a.lean,tilt:a.tilt,shock:a.shock,up:a.up,look:a.look,seat:a.seat,fallen:a.fallen,reaction:a.reaction,held:{...a.held},hands:structuredClone(a.hands),feet:structuredClone(a.feet),depth:a.groundY??a.y,rig:'subject_zero'};}
function propSnapshot(o,c){return {id:o.id,type:o.type,x:o.x,y:o.y,scale:o.scale,angle:o.angle,layer:o.layer,owner:o.owner,hand:o.hand,state:{...o.state},occupied:o.occupied,depth:o.y+(c.objects[o.type].depth_y??0)*o.scale};}
// Segment versus inflated rectangular footprint, including fast swept crossings.
function intersects(a,b,rect){let lo=0,hi=1;for(let i=0;i<2;i++){const d=b[i]-a[i],min=rect[i],max=rect[i+2];if(Math.abs(d)<1e-9){if(a[i]<min||a[i]>max)return false;continue;}let u=(min-a[i])/d,v=(max-a[i])/d;if(u>v)[u,v]=[v,u];lo=Math.max(lo,u);hi=Math.min(hi,v);if(lo>hi)return false;}return true;}
function footprint(o,box,a,c){const rx=c.actor.foot_radius*a.scale,ry=c.actor.foot_depth*a.scale;return [o.x+box[0]*o.scale-rx,o.y+box[1]*o.scale-ry,o.x+box[2]*o.scale+rx,o.y+box[3]*o.scale+ry];}
function collisions(actors,props,prev,c,f,shot){
 for(const a of Object.values(actors)){
  const before=prev[a.id]??xy(a),now=xy(a);
  for(const o of Object.values(props)){
   const spec=c.objects[o.type];if(!spec.collider)continue;
   if(o.type==='chair'&&(a.seat===o.id||a.body?.chair===o.id))continue;
   let boxes=[spec.collider];if(o.type==='door'&&o.state.open)boxes=[[-321,-24,-158,24],[158,-24,321,24]];
   // Moving vehicle footprints follow the same legacy transform as the picture.
   const prevProp=prev['prop:'+o.id]??xy(o),relativeBefore=plus(before,minus(xy(o),prevProp));
   fail(!boxes.some(b=>intersects(relativeBefore,now,footprint(o,b,a,c))), 'COLLISION',a.body?.event??{pointer:`/scenes/${shot.index??0}/actors`},`Foot path intersects ${o.id}; move the path or open the door`,f,[a.id,o.id]);
  }
 }
 const aa=Object.values(actors);for(let i=0;i<aa.length;i++)for(let j=i+1;j<aa.length;j++){
  const a=aa[i],b=aa[j],r=(a.scale+b.scale)*c.actor.foot_radius,d=(a.scale+b.scale)*c.actor.foot_depth;
  const p=minus(prev[a.id]??xy(a),prev[b.id]??xy(b)),q=minus(xy(a),xy(b));
  fail(!intersects(p,q,[-r,-d,r,d]),'COLLISION',a.body?.event??b.body?.event??{pointer:`/scenes/${shot.index??0}/actors`},'Actor foot paths overlap',f,[a.id,b.id]);
 }
}
function checkReach(a,h,local,c,e,f){const sh=c.actor.shoulders[h];fail(length(minus(local,sh))<=c.actor.reach_radius+1e-6,'UNREACHABLE_CONTACT',e,`Hand ${h} cannot reach socket; move actor or prop`,f,[a.id,e?.object].filter(Boolean));}
function contact(log,e,frame,kind,extra={}){log.push({event:e.id,kind,frame,actor:e.actor,...extra});}
function complete(e,a,actors,props,c,f,log){const h=e.hand??'right',o=props[e.object],kind=e.kind;
 if(kind==='walk'||kind==='run'){a.body=null;a.standingAt=xy(a);}
 else if(kind==='grab'||kind==='handoff'){
  const receiver=kind==='handoff'?actors[e.other]:a;
  const grip=socket(o,c.objects[o.type].grip),local=handLocal(receiver,grip);checkReach(receiver,h,local,c,e,f);
  if(kind==='handoff'){const old=o.hand,local=a.hands[old].local.slice();a.held[old]=null;a.carry[old]=null;a.reach[old]={retreat:true,frame:f,local,event:e};}
  receiver.held[h]=o.id;receiver.reach[h]=null;receiver.carry[h]={frame:f,local,angle:o.angle-(receiver.angle+receiver.lean)};
  o.owner=receiver.id;o.hand=h;o.offsetAngle=receiver.carry[h].angle;
  contact(log,e,f,kind,{object:o.id,owner:receiver.id,hand:h,socket:grip,error:length(minus(grip,receiver.hands[h].world))});
 }else if(kind==='interact'){
  const anchor=c.objects[o.type].interact,world=socket(o,anchor),local=handLocal(a,world);checkReach(a,h,local,c,e,f);
  const key=c.objects[o.type].state;o.state[key]=!o.state[key];a.reach[h]={retreat:true,frame:f,local,event:e};contact(log,e,f,kind,{object:o.id,state:{...o.state},socket:world,error:length(minus(world,a.hands[h].world))});
 }else if(kind==='sit'){a.seat=o.id;o.occupied=a.id;a.body=null;contact(log,e,f,kind,{object:o.id});}
 else if(kind==='stand'){const chair=props[a.seat];chair.occupied=null;a.seat=null;a.body=null;a.standingAt=xy(a);contact(log,e,f,kind,{object:chair.id});}
 else if(kind==='fall'){a.fallen=true;a.body=null;contact(log,e,f,kind);}
 else if(kind==='react'){a.reaction=e.reaction;a.react=reactions[e.reaction].slice();a.reactionMove=null;}
}
function begin(e,actors,props,c,f,log,shot){const a=actors[e.actor],o=props[e.object],h=e.hand??'right',kind=e.kind;
 const ok=(v,code,msg)=>fail(v,code,e,msg,f,[a.id,e.other,e.object].filter(Boolean));
 if(kind==='walk'||kind==='run'){
  ok(!a.body&&!a.seat&&!a.fallen&&!hands.some(h=>a.reach[h]&&!a.reach[h].retreat),'STATE_CONFLICT','Actor must be standing and free of reach events to move');
  ok(e.to[1]>=c.environments[shot.environment].floor_y,'INVALID_PATH','Destination is above the floor');
  const plan=gaitPlan(a,e.to,kind,c);ok(plan.distance>1e-5,'INVALID_PATH','Zero-length locomotion');
  ok(plan.steps.length<=e.until_frame-e.at_frame,'INVALID_PATH','Too far for the allotted gait interval');
  a.body={event:e,kind,plan};
 }else if(kind==='grab'||kind==='handoff'||kind==='interact'){
  const r=kind==='handoff'?actors[e.other]:a;
  ok(!a.body&&!r.body&&!a.fallen&&!r.fallen,'STATE_CONFLICT','Participants must be stopped and upright');
  ok(!r.held[h]&&(!r.reach[h]||r.reach[h].retreat),'OWNERSHIP_CONFLICT','Receiving hand is busy');
  if(kind==='grab')ok(!o.owner&&!o.drop,'OWNERSHIP_CONFLICT','Prop is already held or falling');
  if(kind==='handoff')ok(o.owner===a.id,'OWNERSHIP_CONFLICT','Giver does not own this prop');
  const anchor=kind==='interact'?c.objects[o.type].interact:c.objects[o.type].grip;
  const local=handLocal(r,socket(o,anchor));checkReach(r,h,local,c,e,f);
  r.reach[h]={event:e,anchor,from:r.hands[h]?.local??naturalHand(r,h)};
 }else if(kind==='release'){
  ok(o.owner===a.id,'OWNERSHIP_CONFLICT','Actor does not own this prop');
  const hand=o.hand,local=a.hands[hand].local.slice();a.held[hand]=null;a.carry[hand]=null;a.reach[hand]={retreat:true,frame:f,local,event:e};o.owner=null;o.hand=null;
  const landing= c.objects[o.type].landing_y*o.scale;
  const target=e.to??[o.x,a.y-landing];ok(target[1]>=o.y-1e-6,'INVALID_LANDING','Landing must not be above release point');
  ok(target[1]+landing>=c.environments[shot.environment].floor_y,'INVALID_LANDING','Landing must be on the scene floor');
  for(const obstacle of Object.values(props)){const box=c.objects[obstacle.type].collider;if(!box||obstacle.id===o.id||(obstacle.type==='door'&&obstacle.state.open))continue;const ground=[target[0],target[1]+landing],rect=[obstacle.x+box[0]*obstacle.scale,obstacle.y+box[1]*obstacle.scale,obstacle.x+box[2]*obstacle.scale,obstacle.y+box[3]*obstacle.scale];ok(!intersects(ground,ground,rect),'INVALID_LANDING',`Landing intersects ${obstacle.id}`);}
  const span=Math.max(3,Math.ceil(Math.sqrt(2*Math.max(1,target[1]-o.y)/1600)*24));
  o.drop={from:xy(o),to:target,frame:f,span,angle:o.angle,event:e};
  contact(log,e,f,'release',{object:o.id,from:xy(o),to:target});
 }else if(kind==='sit'){
  ok(!a.body&&!a.seat&&!a.fallen&&!o.occupied,'SEAT_CONFLICT','Seat or actor unavailable');
  const dest=plus(socket(o,c.objects[o.type].landing),[0,15*a.scale]);
  ok(length(minus(dest,xy(a)))<=180*a.scale,'UNREACHABLE_CONTACT','Seat is too far away');
  a.standingAt=xy(a);o.occupied=a.id;a.body={event:e,kind,chair:o.id,from:xy(a),to:dest,seatBob:(socket(o,c.objects[o.type].seat)[1]-dest[1])/a.scale+102};
 }else if(kind==='stand'){
  ok(a.seat&&!a.body,'SEAT_CONFLICT','Actor is not seated');a.body={event:e,kind,chair:a.seat,from:xy(a),to:a.standingAt,seatBob:a.seatBob};
 }else if(kind==='fall'){
  ok(!a.body&&!a.seat&&!a.fallen&&!a.held.left&&!a.held.right,'STATE_CONFLICT','Fall requires standing actor and empty hands');a.body={event:e,kind,from:xy(a),to:plus(xy(a),[50*a.scale,-54*a.scale])};a.groundY=a.y;
 }else if(kind==='react'){a.reactionMove={event:e,from:a.react.slice(),to:reactions[e.reaction]};a.gaze=e.other??e.object??null;}
}
function bodyAt(a,f,c,log){
 const b=a.body;let bob=0,angle=a.fallen?1.45:0,feet=null,lean=0;
 if(a.seat&&!b){bob=a.seatBob;}
 if(b){const e=b.event,p=progress(e,f),u=ease(p);
  if(b.plan){[a.x,a.y]=blend(b.plan.from,b.plan.to,u);feet=gaitSample(b.plan,u,a.scale);bob=-Math.sin(Math.PI*u)*Math.abs(Math.sin(u*b.plan.steps.length*Math.PI))*(b.kind==='run'?12:5);lean=(b.kind==='run'?.17:.07)*Math.sign(b.plan.to[0]-b.plan.from[0])*Math.sin(Math.PI*u);
   const k=Math.floor(u*b.plan.steps.length+1e-9);for(let i=b.lastContact??0;i<k&&i<b.plan.steps.length;i++)contact(log,e,f,'gait',{hand:b.plan.steps[i].h,foot:b.plan.steps[i].h,point:b.plan.steps[i].end});b.lastContact=k;
  }else if(b.kind==='sit'||b.kind==='stand'){[a.x,a.y]=blend(b.from,b.to,u);bob=b.seatBob*(b.kind==='sit'?u:1-u);a.seatBob=b.seatBob;}
  else if(b.kind==='fall'){[a.x,a.y]=blend(b.from,b.to,u);angle=1.45*u;}
 }
 if(a.reactionMove){const r=a.reactionMove,p=ease(progress(r.event,f));a.react=r.from.map((v,i)=>mix(v,r.to[i],p));}
 a.angle=angle;a.bob=bob;a.lean=lean+a.react[0];a.tilt=a.react[1];a.shock=a.react[2];a.up=a.react[3];
 a.feet=feet??Object.fromEntries(hands.map(h=>[h,{world:rootWorld(a,[side(h)*31,-18]),planted:!a.fallen&&angle===0&&(!b||!['sit','stand'].includes(b.kind))}]));
 for(const h of hands)a.feet[h].local=rootLocal(a,a.feet[h].world);
}
function propsAt(props,shot,f,c,log){const t=f/24;
 for(const o of Object.values(props)){
  if(o.type==='door'&&o.motion==='open')o.state.open=Boolean(o.open)||t>=shot.hit;
  if(o.type==='vehicle'&&['arrive','depart'].includes(o.motion)){o.originX??=o.x;const u=ease((t-shot.action)/Math.max(.001,shot.hit-shot.action));o.x=o.originX+(o.motion==='arrive'?-1250*(1-u):1250*u);}
  if(o.drop){const d=o.drop,u=clamp((f-d.frame)/d.span),p=u*u;[o.x,o.y]=blend(d.from,d.to,p);o.angle=mix(d.angle,0,p);
   if(f>=d.frame+d.span){const age=f-d.frame-d.span;o.y=d.to[1]-Math.max(0,Math.sin(Math.PI*clamp(age/6))*8*o.scale);if(age===0)contact(log,d.event,f,'landing',{object:o.id,point:xy(o)});if(age>=6)o.drop=null;}
  }
 }
}
function handsAt(actors,props,c,f){
 // Held objects first, so a receiver always reaches toward the current giver socket.
 for(const a of Object.values(actors))for(const h of hands){const carry=a.carry[h],o=props[a.held[h]];if(o&&carry){const local=blend(carry.local,[side(h)*125,-149-15*a.react[3]],ease((f-carry.frame)/8));checkReach(a,h,local,c,{object:o.id},f);const world=handWorld(a,local);o.angle=a.angle+a.lean+o.offsetAngle;[o.x,o.y]=minus(world,rot(mul(c.objects[o.type].grip,o.scale),o.angle));a.hands[h]={local,world,holding:o.id};}}
 for(const a of Object.values(actors))for(const h of hands){if(a.held[h])continue;let local=naturalHand(a,h),r=a.reach[h];
  if(r){if(r.retreat){const p=ease((f-r.frame)/6);local=blend(r.local,local,p);if(p===1)a.reach[h]=null;}
   else {const e=r.event,o=props[e.object],goal=handLocal(a,socket(o,r.anchor));checkReach(a,h,goal,c,e,f);local=blend(r.from,goal,ease(progress(e,f)));}}
  a.hands[h]={local,world:handWorld(a,local),holding:null};
 }
 for(const a of Object.values(actors))if(a.gaze){const o=actors[a.gaze]??props[a.gaze];if(o)a.look=clamp((o.x-a.x)/(140*a.scale),-1,1);}
}
export function cameraAt(shot,actors,objects,f){
 const c=shot.camera,from=c.from,to=c.to??from,window=shot.camera_timing;
 const p=window?ease((f-window.at_frame)/(window.until_frame-window.at_frame)):c.mode==='static'?0:ease((f-shot.start_frame)/Math.max(1,shot.end_frame-shot.start_frame-1));
 let x=mix(from[0],to[0],p),y=mix(from[1],to[1],p),z=mix(from[2],to[2],p);
 if(c.mode==='track'){const target=actors.find(a=>a.id===c.target)??objects.find(o=>o.id===c.target);if(!target)throw new Error('Missing camera target');x+=target.x;y+=target.y;}
 const t=f/24,shake=(c.shake??0)*Math.exp(-Math.max(0,t-shot.hit)*3)*ease((t-shot.hit+.16)/.16);
 return {x,y,z,shakeX:Math.sin(t*53)*shake,shakeY:Math.sin(t*37)*shake*.7};
}
export function project(world,camera,profile=1){return [(540+camera.shakeX+(world[0]-camera.x)*camera.z)*profile,(910+camera.shakeY+(world[1]-camera.y)*camera.z)*profile];}
export function compileShot(shot,catalog){
 const actors=Object.assign(Object.create(null),Object.fromEntries(shot.actors.map(a=>[a.id,actorInit(a)]))),props=Object.assign(Object.create(null),Object.fromEntries(shot.objects.map(o=>[o.id,propInit(o)])));
 const events=(shot.events??[]).slice().sort(order),frames=[],contacts=[],prev=Object.create(null);
 for(const e of events)fail(Number.isInteger(e.at_frame)&&e.at_frame>=shot.start_frame&&e.at_frame<shot.end_frame&&(!('until_frame' in e)||(Number.isInteger(e.until_frame)&&e.until_frame>=e.at_frame+2&&e.until_frame<shot.end_frame)),'EVENT_OUT_OF_SCENE',e,'Invalid resolved frame interval',e.at_frame);
 for(let f=shot.start_frame;f<shot.end_frame;f++){
  for(const a of Object.values(actors))bodyAt(a,f,catalog,contacts);propsAt(props,shot,f,catalog,contacts);handsAt(actors,props,catalog,f);
  for(const e of events.filter(e=>e.until_frame===f))complete(e,actors[e.actor],actors,props,catalog,f,contacts);
  // A completed grab/handoff is already at its contact transform; update ownership before release.
  handsAt(actors,props,catalog,f);
  for(const e of events.filter(e=>e.at_frame===f&&e.kind==='release'))begin(e,actors,props,catalog,f,contacts,shot);
  for(const e of events.filter(e=>e.at_frame===f&&e.kind!=='release'))begin(e,actors,props,catalog,f,contacts,shot);
  handsAt(actors,props,catalog,f);
  collisions(actors,props,prev,catalog,f,shot);
  for(const a of Object.values(actors))prev[a.id]=xy(a);for(const o of Object.values(props))prev['prop:'+o.id]=xy(o);
  const av=Object.values(actors).sort(order).map(snapshot),pv=Object.values(props).sort(order).map(o=>propSnapshot(o,catalog));
  // Verify actual transformed attachment on every held frame, not just at contact.
  for(const o of pv.filter(o=>o.owner)){const a=av.find(a=>a.id===o.owner),p=socket(o,catalog.objects[o.type].grip);fail(length(minus(p,a.hands[o.hand].world))<=2,'CONTACT_DRIFT',null,'Held socket drift exceeds two world pixels',f,[o.id,a.id]);}
  frames.push({frame:f,actors:av,objects:pv,camera:cameraAt(shot,av,pv,f),dip:0});
 }
 for(const a of Object.values(actors)){fail(!a.held.left&&!a.held.right,'UNRELEASED_PROP',null,'Release all held props before cut',shot.end_frame-1,[a.id]);fail(!a.seat,'OCCUPIED_SEAT',null,'Stand before cut',shot.end_frame-1,[a.id]);}
 for(const o of Object.values(props))fail(!o.drop,'UNSETTLED_PROP',o.drop?.event,'Allow landing and settling before cut',shot.end_frame-1,[o.id]);
 return {frames,contacts};
}
export function sampleShot(shot,absoluteFrame,catalog){if(!Number.isInteger(absoluteFrame)||absoluteFrame<shot.start_frame||absoluteFrame>=shot.end_frame)throw new RangeError('Frame outside shot');return compileShot(shot,catalog).frames[absoluteFrame-shot.start_frame];}
export function compileTimeline(data,catalog){
 const shots=data.shots.map(s=>({id:s.id,start_frame:s.start_frame,end_frame:s.end_frame,...compileShot(s,catalog)}));
 for(let i=1;i<shots.length;i++){const transition=data.shots[i].transition;if(transition?.kind!=='dip')continue;const n=transition.frames,prior=shots[i-1].frames,next=shots[i].frames;for(let j=0;j<n;j++){prior[prior.length-n+j].dip=ease((j+1)/n);next[j].dip=ease(1-j/n);}}
 return {schema:1,fps:24,shots};
}
