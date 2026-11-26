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
// V7.2 environments: original Lemo toon primitives, hard-edged shadows and consistent outlines.
const wall=(c,f,h=1020)=>{flat(rect(-1800,-1400,4700,4500),c);poly([[-1800,h],[2900,h],[2900,3100],[-1800,3100]],f,5);};
function floorLines(h,c){for(let x=-1800;x<3000;x+=240)stroke([[540+(x-540)*.36,h],[x,2900]],3,{line:c});for(const y of [h+70,h+180,h+345,h+600,h+960,h+1430])stroke([[-1800,y],[2900,y]],3,{line:c});}
function lamp(x,y){shape(rr(x-130,y,260,36,8),{fill:'#424958',lw:5});flat(rect(x-110,y+8,220,18),'#d6d4b4');}
function bedroom(){wall('#4c5264','#686371');floorLines(1020,'#4c485a');flat(rect(-1600,940,4300,55),'#333a4c');
 box(85,300,465,405,'#303949',7);box(108,325,419,355,'#23354d',5);flat(rect(118,333,398,90),'#3b5571');shape(ell(420,398,41,41),{fill:'#d7d9cc',lw:4});for(let i=0;i<7;i++){let x=120+i*58;flat(rect(x,575-hash(i)*95,43,180),'#172536');}stroke([[318,329],[318,678]],9,{line:'#68727c'});stroke([[110,502],[527,502]],8,{line:'#68727c'});
 box(85,835,380,290,'#44383f',6);shape(rr(95,855,390,200,18),{fill:'#b2b4b5',lw:6});shape(rr(102,855,158,93,19),{fill:'#d9d7c9',lw:5});shape(rr(245,864,250,187,12),{fill:'#637e8b',lw:6,shade:()=>flat(rect(240,980,300,90),'#435968')});box(115,1055,25,105,'#3a303b',5);box(435,1055,25,105,'#3a303b',5);
 box(715,800,270,255,'#655663',7);box(690,775,320,38,'#8b7775',5);for(let y of [850,930]){box(735,y,230,60,'#77636a',4);stroke([[827,y+28],[877,y+28]],6,{line:'#36303c'});}stroke([[945,775],[945,600]],8,{line:'#434454'});poly([[876,595],[1002,595],[1032,686],[847,686]],'#d5b27c',6);
}
function laboratory(){wall('#475969','#66757b');floorLines(1050,'#475962');flat(rect(-1500,185,4100,105),'#263748');for(let x=-500;x<1700;x+=550)lamp(x,227);
 for(let x of [-90,720]){box(x,345,410,465,'#566e7a',7);box(x+25,370,360,342,'#283f4b',5);for(let y=400;y<690;y+=85){stroke([[x+50,y],[x+360,y]],5,{line:'#79969b'});for(let k=0;k<5;k++)flat(rect(x+60+k*60,y+15,30,18),k%2?'#b9a16b':'#5c9b91');}}
 box(62,910,340,204,'#435560',6);box(28,870,414,47,'#94a4a7',6);for(let x of [79,356])box(x,1114,22,72,'#34414e',4);shape(rr(100,795,90,75,8),{fill:'#9ab3b4',lw:5});box(208,777,132,93,'#324654',6);flat(rect(221,793,106,53),'#b4cbd0');
}
function city(){wall('#2a3b52','#4a5260',790);flat(rect(-1700,-900,4300,490),'#3f5976');shape(ell(840,245,71,71),{fill:'#c8ced0',lw:4});
 for(let i=-4;i<8;i++){let x=i*155,y=405-hash(i+30)*240;box(x,y,146,790-y,i%2?'#526579':'#3b4c62',5);for(let a=0;a<3;a++)for(let b=0;b<6;b++){let yy=y+45+b*72;if(yy<750)flat(rect(x+19+a*42,yy,24,36),hash(i*19+a*5+b)>.83?'#c4ae77':'#25374d');}}
 for(let i of [-1,1]){let x=i<0?-330:790;poly([[x,785],[x+620,785],[x+840,3100],[x-620,3100]],'#777d80',5);}poly([[390,790],[690,790],[1700,3100],[-620,3100]],'#333e4c',5);for(let y of [850,965,1150,1450,1900])flat(rect(528-(y-790)*.013,y,24+(y-790)*.026,35+(y-790)*.13),'#b8ad83');
 for(let [x,y] of [[180,980],[870,1050],[-130,1350],[1240,1420]]){stroke([[x,y],[x,y-440],[x+80,y-440]],12,{line:'#283645'});shape(rr(x+45,y-455,95,31,8),{fill:'#c8bd94',lw:4});}
}
function bunker(){wall('#464f52','#555d5d',1050);floorLines(1050,'#3e494d');for(let y=210;y<1060;y+=140)stroke([[-1000,y],[2000,y]],4,{line:'#303c40'});for(let i=-3;i<6;i++){let x=i*280;box(x,145,40,910,'#6e7774',5);flat(rect(x+5,152,9,890),'#9aa19a');}flat(rect(-1000,920,3000,65),'#756951');for(let x=-800;x<2000;x+=110)poly([[x,920],[x+38,920],[x+86,985],[x+48,985]],'#384247',3);lamp(540,250);box(120,550,160,185,'#353f43',6);for(let y=580;y<710;y+=40)flat(rect(144,y,112,13),'#657b76');}
function forest(){wall('#334e54','#47564f',965);flat(rect(-1800,-900,4700,500),'#3e6471');for(let i=-5;i<11;i++){let x=i*138,y=400+hash(i+8)*320;poly([[x-100,960],[x+35,y-310],[x+165,960]],'#31474a',4);}poly([[425,965],[650,965],[1600,3100],[-400,3100]],'#746b60',5);
 for(let i of [-2,-1,0,1,2,3]){let x=i*330+130;poly([[x-34,1120],[x-18,-400],[x+40,-400],[x+58,1120]],'#514b4d',6);for(let y of [170,450,710]){poly([[x+6,y],[x-170,y-145],[x-155,y-172],[x+20,y-45]],'#514b4d',5);shape(ell(x-150,y-145,160,82),{fill:'#3b5854',lw:5});}}
 for(let i=0;i<26;i++){let x=hash(i*13+10)*1650-280,y=1030+hash(i*7)*520;if(x>400&&x<720)continue;poly([[x-30,y],[x-12,y-37],[x,y-13],[x+13,y-57],[x+34,y]],'#68775f',3);}
}
function spaceship(){wall('#42576b','#596b7a',1050);floorLines(1050,'#364c62');poly([[-1600,-900],[2800,-900],[1750,190],[-650,190]],'#26394e',7);for(let x=-450;x<1800;x+=650){lamp(x,200);poly([[x,260],[x+65,275],[x+65,1035],[x,1050]],'#78909a',6);}flat(rect(-1000,960,3000,35),'#9ac5c6');for(let x of [-260,850]){box(x,850,400,265,'#405563',6);poly([[x-25,845],[x+420,845],[x+365,750],[x+25,750]],'#6d8793',6);for(let k=0;k<6;k++)flat(rect(x+36+k*53,812,30,15),k%3?'#98c6c0':'#d3aa74');}}
const environments={station,bedroom,laboratory,city,bunker,forest,spaceship};
function displayLines(o,t,s,w,y,step,font){let active=t>=s.action,lines=active?(o.after??o.lines):o.lines;lines.forEach((v,i)=>text(v,0,y+i*step,{font:`bold ${font}px Arial`,fill:i?'#b2d5d2':'#e6c77d'}));}
function scenePhone(o,t,s){let p=eased(t,s.action,s.action+.25),j=o.motion==='ring'&&t>=s.action&&t<s.hit?Math.sin(t*50)*5:0;push();translate(o.x+j,o.y);scale(o.scale??1);shape(rr(-75,-125,150,250,20),{fill:'#293343',lw:7});shape(rr(-62,-106,124,205,10),{fill:t<s.action&&o.motion!=='static'?'#1d2c3b':'#416777',lw:4});if(t>=s.action||o.motion==='static'){displayLines(o,t,s,124,-48,32,21);flat(rect(-36,75,72,6),'#b8c6c8');}if(j){stroke([[-92,-60],[-108,-30],[-96,5]],5,{line:'#c6d6c9'});stroke([[92,-60],[108,-30],[96,5]],5,{line:'#c6d6c9'});}pop();}
function sceneDoor(o,t,s){push();translate(o.x,o.y);scale(o.scale??1);shape(rr(-192,-500,384,502,22),{fill:'#2c3944',lw:9});box(-165,-470,330,470,'#162632',6);let d=o.open?1:o.motion==='open'?eased(t,s.action,s.hit):0;for(const side of [-1,1]){push();translate(side*d*158,0);box(side<0?-163:0,-470,163,470,'#687e87',7);box(side<0?-145:18,-440,124,145,'#3b5260',5);flat(rect(side<0?-152:9,-275,141,20),'#b6a174');pop();}box(204,-295,52,103,'#293944',6);shape(ell(230,-261,13,13),{fill:o.motion==='lock'&&t>=s.action?'#b45654':d>.25?'#8bb5a0':'#d4ae6f',lw:3});pop();}
function sceneMonitor(o,t,s){push();translate(o.x,o.y);scale(o.scale??1);box(-24,100,48,83,'#465560',5);shape(rr(-232,-135,464,270,20),{fill:'#384957',lw:7});shape(rr(-211,-115,422,221,12),{fill:'#152e39',lw:5});let on=o.motion!=='flicker'||t>=s.action&&(t>s.action+.5||Math.sin(t*43)>.05);if(on){for(let i=0;i<5;i++)flat(rect(-194,-95+i*40,387,2),'#304b51');displayLines(o,t,s,420,-59,58,35);}shape(ell(199,119,7,7),{fill:'#94bd9e',lw:2});pop();}
function sceneVehicle(o,t,s){const d=eased(t,s.action,s.hit);push();translate(o.x+(o.motion==='arrive'?-1250*(1-d):o.motion==='depart'?1250*d:0),o.y);scale(o.scale??1);for(let x of [-215,215])shape(ell(x,-18,56,56),{fill:'#242b38',lw:7});shape(rr(-340,-160,680,145,46),{fill:'#697b86',lw:8,shade:()=>flat(rect(-350,-70,700,70),'#485c6a')});poly([[-220,-160],[-142,-260],[125,-260],[248,-160]],'#465e70',7);poly([[-186,-174],[-126,-240],[7,-240],[7,-174]],'#a1b9bc',5);poly([[25,-174],[25,-240],[113,-240],[206,-174]],'#7c9ca5',5);shape(rr(270,-117,60,43,12),{fill:'#dfc88b',lw:5});shape(rr(-330,-113,44,40,9),{fill:'#b15e59',lw:4});pop();}
function sceneWindow(o,t,s){push();translate(o.x,o.y);scale(o.scale??1);shape(rr(-380,-250,760,500,75),{fill:'#78909b',lw:8});shape(rr(-348,-220,696,440,55),{fill:'#17283d',lw:6});for(let i=0;i<43;i++){let x=hash(i*17+8)*590-295,y=hash(i*9+71)*350-175;flat(ell(x,y,2+hash(i)*3,2+hash(i)*3,12),'#b9c5cf');}let show=o.motion==='reveal'?eased(t,s.action,s.hit):1;if(o.view==='earth'||o.view===undefined){push();translate(0,(1-show)*350);shape(ell(20,30,150,150),{fill:'#477c9c',lw:5,shade:()=>{flat([[-170,0],[-35,-95],[48,-80],[86,-25],[30,15],[-45,70]],'#668d83');flat([[65,25],[163,55],[100,150],[30,132]],'#83988a');flat([[25,-160],[175,-130],[175,175],[55,175],[100,20]],'#32495f');}});if(o.motion==='darken'){g.save();g.globalAlpha=.96*eased(t,s.action,s.hit);flat(ell(20,30,149,149),'#142437');g.restore();}pop();}if(o.motion==='reveal'&&show<1){let a=(1-show)*218;box(-345,-220,690,a,'#526975',4);box(-345,220-a,690,a,'#526975',4);}pop();}
function sceneEquipment(o,t,s){push();translate(o.x,o.y);scale(o.scale??1);box(-152,-105,304,380,'#536b75',7);shape(rr(-127,-342,254,275,38),{fill:'#223947',lw:7});let on=o.motion==='static'||t>=s.action;let pul=on?.5+.5*Math.sin(t*8):0;shape(ell(0,-207,85,104),{fill:on?'#558f98':'#394f5d',lw:6,shade:()=>flat(rect(-10,-330,110,240),'#3e606e')});if(on&&o.beacon){g.save();g.globalAlpha=.14+.06*pul;flat(ell(0,-207,200,200),'#b8d2b8');g.restore();}if(on){stroke([[-54,-207],[-20,-248],[18,-165],[55,-215]],7,{line:o.motion==='alarm'?'#d28178':'#bad6c4'});shape(ell(0,-207,22+pul*9,22+pul*9),{fill:'#d8dbb7',lw:3});}for(let i=0;i<3;i++){box(-112+i*80,-65,62,45,'#273d49',4);flat(rect(-102+i*80,-54,42,19),on?(i===2&&o.motion==='alarm'?'#b85c5d':'#a4c7b2'):'#4a626b');}for(let y of [35,75,115,155])stroke([[-110,y],[110,y]],6,{line:'#344b58'});pop();}
function environmentalFX(s,t){let a=eased(t,s.action,s.action+.35);g.save();if(s.effect==='darkness'||s.effect==='power_failure'||s.effect==='flicker'){let q=s.effect==='darkness'?.20:s.effect==='power_failure'?.41*a:(t>=s.action&&t<s.hit?(.12+.24*(Math.sin(t*38)>.1)):0);g.fillStyle=`rgba(12,18,32,${q})`;g.fillRect(0,0,1080,1920);}if(s.effect==='rain'){g.strokeStyle='rgba(170,204,218,.40)';g.lineWidth=3;g.beginPath();for(let i=0;i<90;i++){let x=(hash(i*11+3)*1400+t*120)%1400-160,y=(hash(i*23+11)*2000+t*900)%2000;g.moveTo(x,y);g.lineTo(x-14,y+58);}g.stroke();}if(s.effect==='smoke'){for(let i=0;i<9;i++){let x=(hash(i+3)*1400+t*(19+i*3))%1400-160,y=1200-hash(i+17)*430;g.fillStyle='rgba(170,181,180,.065)';g.beginPath();g.ellipse(x,y,210,85,0,0,Math.PI*2);g.fill();}}g.restore();}
function sceneActor(o,t,s){
 const p=eased(t,s.start,s.end),a=eased(t,s.action,s.hit),q=Math.floor(t*12)/12;
 let x=o.x,y=o.y,z=o.scale??1,step=0,bob=2*Math.sin(q*5),lean=0,up=0,shock=0,tilt=0,right=[20,85],left=[-10,86],look=o.look??1;
 const motion=o.motion??'idle';const delay=o.delay??0;
 const at=eased(t,s.action+delay,s.hit+delay);
 if(motion==='walk'||motion==='enter'||motion==='recoil'||motion==='run'){
   const k=eased(t,s.start+(s.end-s.start)*(o.begin??.08),s.start+(s.end-s.start)*(o.finish??.88));
   x=lerp(x,o.to_x??x,k);y=lerp(y,o.to_y??y,k);z=lerp(z,o.to_scale??z,k);
   step=(motion==='run'?42:22)*Math.sin(q*(motion==='run'?29:20))*Math.sin(Math.PI*k);bob=(motion==='run'?13:6)*Math.abs(Math.sin(q*(motion==='run'?29:20)))*Math.sin(Math.PI*k);lean=motion==='recoil'?-.15*Math.sin(Math.PI*k):.08*Math.sin(Math.PI*k);shock=motion==='recoil'?.8*a:.12;
 }
 if(motion==='look_up'){up=.85*at;tilt=-.22*at;shock=.65*at;}
 if(motion==='raise'){right=[20+45*at,85-125*at];tilt=-.1*at;shock=.35*at;}
 if(motion==='point'){right=[20+105*at,85-95*at];shock=.45*at;}
 if(motion==='startle'){shock=.9*at;lean=-.18*at;left=[-10-35*at,86-55*at];right=[20+35*at,85-55*at];}
 if(o.visible_after==='action'&&t<s.action+(o.visible_delay??0))return;
 let sit=0,fall=0;
 if(motion==='run'){lean=.20*Math.sin(Math.PI*p);right=[35,45+38*Math.sin(q*29)];left=[-20,45-38*Math.sin(q*29)];}
 if(motion==='sit'){sit=at;bob-=72*at;right=[35,64];left=[-25,65];}
 if(motion==='hide'){bob+=32*at;y-=18*at;tilt=.18*at;shock=.65*at;right=[35,20];left=[-30,20];}
 if(motion==='fall'){fall=1.43*at;shock=.9*at;right=[95,-32];left=[-95,-30];}
 if(motion==='grab'||motion==='interact'){const target=s.objects[o.target];let tx=(target.x-x)/z-55,ty=(target.y-y)/z+214-bob;right=[lerp(20,clamp(tx,-160,160),at),lerp(85,clamp(ty,-160,145),at)];shock=.25*at;}
 push();translate(x,y);rotate(fall);zero({x:0,y:0,s:z,step,bob,lean,tilt,look,up,shock,left,right,sit,fist:motion==='grab'});pop();
}
const drawObjects={clock:sceneClock,board:sceneBoard,train:sceneTrain,phone:scenePhone,door:sceneDoor,monitor:sceneMonitor,vehicle:sceneVehicle,window:sceneWindow,equipment:sceneEquipment};
window.DUR=DUR;
window.render=function(t){
 frame(t,{amp:1.3});S.lwScale=1;g.fillStyle='#263449';g.fillRect(0,0,1080,1920);
 const s=SHOTS.find(v=>t>=v.start&&t<v.end)??SHOTS[SHOTS.length-1];
 const p=eased(t,s.start,s.end),c=s.camera;let from=c.from,to=c.to??from;
 const shake=(c.shake??0)*Math.exp(-Math.max(0,t-s.hit)*3)*eased(t,s.hit-.16,s.hit);push();translate(540+Math.sin(t*53)*shake,910+Math.sin(t*37)*shake*.7);scale(lerp(from[2],to[2],p));translate(-lerp(from[0],to[0],p),-lerp(from[1],to[1],p));
 environments[s.environment]();
 for(const o of s.objects)if(!o.foreground)drawObjects[o.type](o,t,s);
 for(const o of s.actors)sceneActor(o,t,s);
 for(const o of s.objects)if(o.foreground)drawObjects[o.type](o,t,s);
 pop();environmentalFX(s,t);
};
