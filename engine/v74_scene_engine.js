// V7.4B scene layer. Uses the approved Lemo toon primitives and original Zero artwork.
// Compiled pose is shared with the Node validation path; drawing never changes state.
const draw74Objects={clock:sceneClock,board:sceneBoard,train:sceneTrain,phone:scenePhone,door:door74,monitor:sceneMonitor,vehicle:sceneVehicle,window:sceneWindow,equipment:sceneEquipment,keycard:card74,canister:canister74,chair:chair74,console:console74};
function card74(o){push();translate(o.x,o.y);scale(o.scale??1);shape(rr(-48,-24,96,48,7),{fill:'#b1c2b9',lw:5,shade:()=>flat(rect(-48,9,96,15),'#5e7d7b')});box(-35,-13,25,19,'#d3bc78',3);for(let i=0;i<3;i++)stroke([[3,-10+i*8],[27,-10+i*8]],3,{line:'#53666d'});pop();}
function canister74(o){push();translate(o.x,o.y);scale(o.scale??1);shape(rr(-45,-73,90,153,23),{fill:'#657f85',lw:6,shade:()=>flat(rect(10,-73,35,160),'#3f5864')});box(-30,-78,60,23,'#394b59',5);shape(rr(-21,-57,42,25,5),{fill:'#adc3bb',lw:4});box(-34,4,68,34,'#c8a86d',4);stroke([[-24,20],[23,20]],6,{line:'#4b5a61'});pop();}
function chair74(o){push();translate(o.x,o.y);scale(o.scale??1);shape(rr(-99,-248,198,171,18),{fill:'#4e6776',lw:7,shade:()=>flat(rect(28,-253,71,180),'#344b5a')});for(const x of [-79,65])box(x,-62,14,62,'#333c4d',5);shape(rr(-94,-84,188,25,9),{fill:'#778a8d',lw:6});for(const x of [-100,83]){box(x,-135,16,67,'#3c5160',5);shape(rr(x-8,-140,33,13,5),{fill:'#809298',lw:4});}stroke([[-72,-16],[72,-16]],5,{line:'#465765'});pop();}
function console74(o){push();translate(o.x,o.y);scale(o.scale??1);shape(rr(-106,-183,212,183,12),{fill:'#4c6575',lw:7,shade:()=>flat(rect(30,-190,76,200),'#304957')});poly([[-124,-185],[124,-185],[95,-253],[-95,-253]],'#708c93',6);shape(ell(0,-220,27,16),{fill:o.active?'#bcdbad':'#c88972',lw:5});for(const x of [-70,65])shape(ell(x,-220,10,8),{fill:'#d6c486',lw:3});box(-71,-158,142,55,'#263d4a',5);text(o.active?'ONLINE':'STANDBY',0,-131,{font:'bold 19px Arial',fill:o.active?'#c7dfc0':'#c9b59a'});pop();}
function door74(o,t,s){push();translate(o.x,o.y);scale(o.scale??1);let d=o.open?1:o.motion==='open'?eased(t,s.action,s.hit):0;box(-192,-500,384,30,'#2c3944',7);box(-192,-470,27,470,'#2c3944',6);box(165,-470,27,470,'#2c3944',6);for(const side of [-1,1]){push();translate(side*d*158,0);box(side<0?-163:0,-470,163,470,'#687e87',7);box(side<0?-145:18,-440,124,145,'#3b5260',5);flat(rect(side<0?-152:9,-275,141,20),'#b6a174');pop();}box(204,-295,52,103,'#293944',6);shape(ell(230,-261,13,13),{fill:o.motion==='lock'&&t>=s.action?'#b45654':d>.25?'#8bb5a0':'#d4ae6f',lw:3});pop();}
function renderProp74(o,authored,t,s){const merged={...authored,...o,active:o.state.active};if(o.type==='door'&&authored.motion!=='open'){merged.open=o.state.open;merged.motion=authored.motion??'static';}else if(o.type==='door')merged.open=authored.open??false;if(o.type==='vehicle')merged.motion='static';push();translate(o.x,o.y);rotate(o.angle);draw74Objects[o.type]({...merged,x:0,y:0},t,s);pop();}
function held74(o,P,hp,angle,t,s){const grip=CATALOG.objects[o.type].grip;const authored=s.objects.find(p=>p.id===o.id);hand(hp[0],hp[1],angle,16,col.face,{fist:true,lw:5});push();translate(hp[0],hp[1]);rotate(o.angle-P.angle-P.lean);scale(o.scale/P.scale);translate(-grip[0],-grip[1]);draw74Objects[o.type]({...authored,x:0,y:0,scale:1,motion:'static'},t,s);pop();
 // Small front fingers overlap the gripped edge rather than hiding the whole prop.
 push();translate(hp[0],hp[1]);rotate(angle);shape(rr(-7,-10,15,15,5),{fill:col.face,lw:3});stroke([[1,-6],[5,0]],2,{line:col.fs});pop();}
function zero74(P,objects,t,s){
 push();translate(P.x,P.y);rotate(P.angle);scale(P.scale);const bob=P.bob;
 for(const [i,h] of [[-1,'left'],[1,'right']]){
  const hip=[i*25,-102+bob],ank=P.feet[h].local,dy=ank[1]+18;
  if(P.seat){const knee=[hip[0]+i*35,hip[1]+22];shape(noodle(hip,knee,i*5,39,34),{fill:col.pants,lw:6});shape(noodle(knee,ank,-i*6,34,30),{fill:col.pants,lw:6,shade:()=>flat(rect(ank[0],ank[1]-130,85,150),col.ps)});}
  else shape(noodle(hip,ank,i*5,39,30),{fill:col.pants,lw:6,shade:()=>flat(rect(ank[0],ank[1]-140,85,150),col.ps)});
  shape(spline([[ank[0]-23,-4+dy],[ank[0]-19,-26+dy],[ank[0]+12,-28+dy],[ank[0]+39,-10+dy],[ank[0]+37,dy],[ank[0]-19,2+dy]]),{fill:col.shoe,lw:6,shade:()=>flat(rect(ank[0]-45,-4+dy,110,14),'#555363')});
 }
 push();translate(0,bob);rotate(P.lean);
 const arm=(sx,h)=>{const sh=[sx*55,-214],hp=P.hands[h].local;shape(noodle(sh,hp,sx*17,37,28),{fill:col.hood,lw:6,shade:()=>flat(rect(hp[0]-2,-390,180,400),col.shade)});const angle=Math.atan2(hp[1]-sh[1],hp[0]-sh[0]),held=objects.find(o=>o.id===P.held[h]);if(held)held74(held,P,hp,angle,t,s);else hand(hp[0],hp[1],angle,16,col.face,{lw:5});};
 arm(-1,'left');
 // The following torso, hoodie and face geometry is the original approved rig.
 shape(spline([[0,-252],[53,-236],[69,-181],[58,-107],[0,-99],[-57,-107],[-72,-183],[-54,-235]]),{fill:col.hood,lw:7,shade:()=>flat([[15,-260],[88,-240],[100,-80],[20,-80],[40,-154]],col.shade)});
 shape(spline([[-46,-142],[-34,-126],[30,-126],[45,-142],[23,-154],[-23,-154]]),{fill:col.shade,lw:4});
 stroke([[-20,-238],[-17,-204]],4,{line:'#c0a8ae'});stroke([[19,-237],[15,-203]],4,{line:'#c0a8ae'});
 push();translate(0,-305);rotate(P.tilt);
 shape(ell(0,-2,88,103),{fill:col.hood,lw:7,shade:()=>flat([[18,-115],[108,-110],[110,120],[32,110],[52,-2]],col.shade)});
 shape(ell(0,-8,69,83),{fill:col.face,lw:6,shade:()=>flat([[30,-100],[85,-90],[88,90],[7,85],[44,35]],col.fs)});
 const lx=P.look*9,ly=P.up*-15;for(const x of [-25,25])shape(ell(x+lx,-14+ly,10+P.shock*2,19+P.shock*4,24),{fill:'#151421',stroke:false,boil:.2});
 pop();arm(1,'right');pop();pop();
}
function accents74(s){const n=s.detail==='dense'?20:s.detail==='sparse'?3:10;let seed=0;for(const ch of s.id+'_'+s.environment)seed=(seed*31+ch.charCodeAt(0))>>>0;const floor=CATALOG.environments[s.environment].floor_y;for(let i=0;i<n;i++){const x=-650+hash(seed+i*3)*2400,y=floor+30+hash(seed+i*7+12)*600;stroke([[x,y],[x+18+hash(seed+i+5)*38,y+2]],3,{line:'rgba(35,42,49,.25)',boil:.1});}}
const RESOLVED=compileTimeline(DATA,CATALOG);
window.DUR=DUR;
window.render=function(t){
 const f=Math.max(0,Math.min(DATA.duration_frames-1,Math.round(t*24))),s=SHOTS.find(v=>f>=v.start_frame&&f<v.end_frame),p=RESOLVED.shots[s.index].frames[f-s.start_frame],c=p.camera;
 frame(f/24,{amp:1.3});S.lwScale=1;g.fillStyle='#263449';g.fillRect(0,0,1080,1920);push();translate(540+c.shakeX,910+c.shakeY);scale(c.z);translate(-c.x,-c.y);environments[s.environment]();accents74(s);
 const props=p.objects.filter(o=>!o.owner),draw=o=>renderProp74(o,s.objects.find(a=>a.id===o.id),f/24,s);
 props.filter(o=>o.layer==='back').sort((a,b)=>a.depth-b.depth||a.id.localeCompare(b.id)).forEach(draw);
 const depth=[...props.filter(o=>o.layer==='depth').map(o=>({...o,kind:'prop'})),...p.actors.map(o=>({...o,kind:'actor'}))];depth.sort((a,b)=>a.depth-b.depth||Number(a.kind==='actor')-Number(b.kind==='actor')||a.id.localeCompare(b.id));
 for(const o of depth){if(o.kind==='actor')zero74(o,p.objects,f/24,s);else draw(o);}
 props.filter(o=>o.layer==='front').sort((a,b)=>a.depth-b.depth||a.id.localeCompare(b.id)).forEach(draw);pop();environmentalFX(s,f/24);
 if(p.dip){g.save();g.globalAlpha=p.dip;g.fillStyle='#172432';g.fillRect(0,0,1080,1920);g.restore();}
};
// This trace is for test inspection; no runtime mutation or model calls.
window.V74_TRACE=RESOLVED;
