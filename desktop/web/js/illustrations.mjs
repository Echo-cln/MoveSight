// Additional exercise teaching diagrams. Linear interpolation is for display only.
import {EX} from './library.mjs';
import {exampleIds,renderExerciseExample} from './examples.mjs';
export function diagram(id,t,compact){
  if(exampleIds.has(id))return renderExerciseExample(id,t,compact);
  if(['deadbug','bridge'].includes(id))return '';
  if(id==='romanian')return renderExerciseExample('deadlift',1-t,compact);
  const accent='#baff39',body=compact?'#909a8c':'#abb6aa';
  const line=(a,b,w=9,c=body)=>'<path stroke="'+c+'" stroke-linecap="round" stroke-width="'+w+'" d="M'+a+' L'+b+'"/>';
  const dot=(p,r=4,c=accent)=>'<circle cx="'+p[0]+'" cy="'+p[1]+'" r="'+r+'" fill="'+c+'"/>';
  const ease=(a,b)=>a.map((x,i)=>x+t*(b[i]-x));
  let s=[125,68],h=[125,125],k=[170,125],a=[170,182],e=[130,100],w=[160,102],legs=[],arms=[],floor=194,stand=true,rig='',feet=true;
  const pair=(x,y)=>[[140-x,y],[140+x,y]];
  switch(id){
    case 'legCurl':case 'legExtend':case 'legPress': {
      const q=id==='legCurl'?1-t:t;
      const angle=(1-q)*Math.PI/2;
      if(id==='legPress'){k=[157+15*q,95+20*q];a=[166+53*q,145-30*q];rig=line([a[0]+4,a[1]-20],[a[0]+4,a[1]+20],6)}
      else a=[170+51*Math.cos(angle),125+51*Math.sin(angle)];break;
    }
    case 'hipOut':case 'hipIn': {
      const d=13+35*(id==='hipIn'?1-t:t);s=[140,60];h=[140,114];legs=pair(d,141).map(([x,y])=>[[x,y],[x,181]]);
      arms=pair(30,85).map(([x,y])=>[[x,y],[x,114]]);break;
    }
    case 'seatedCalf':a=[170,180-12*t];break;
    case 'singleCalf':s=[130,56-12*t];h=[130,111-12*t];legs=[[[130,147-12*t],[130,182-12*t]],[[147,142],[113,164]]];e=[124,s[1]+29];w=[129,s[1]+56];stand=false;break;
    case 'machineCrunch':s=[125+32*t,68+15*t];e=[s[0]+28,s[1]+4];w=[s[0]+12,s[1]-17];break;
    case 'bench':case 'supineCrunch':case 'reverseCrunch':{
      stand=false;s=[85,143];h=[154,143];k=[198,112];a=[226,178];e=[97,123];w=[78,137];
      if(id==='bench'){e=ease([53,141],[86,108]);w=ease([55,111],[87,74]);k=[203,143];rig=line([56,153],[190,153],6)+line([w[0]-11,w[1]],[w[0]+11,w[1]],8,accent)}
      if(id==='supineCrunch'){s=ease(s,[103,99]);e=[s[0]+20,s[1]-15];w=[s[0]-9,s[1]-8];}
      if(id==='reverseCrunch'){h=[154-7*t,143-13*t];k=[154-29*t,95];a=[199-31*t,95-22*t];e=[111,147];w=[141,147];}break;
    }
    case 'machineChestPress':e=ease([103,92],[158,72]);w=ease([137,74],[191,75]);break;
    case 'machineChestFly':s=[140,63];h=[140,122];legs=pair(19,138).map(([x,y])=>[[x,y],[x,180]]);arms=pair(57-28*t,75).map(([x,y],i)=>[[x,y],pair(83-77*t,60)[i]]);break;
    case 'seatedCableRow':e=ease([161,77],[105,95]);w=ease([196,83],[140,94]);k=[170,137];a=[214,152];rig=line(w,[255,82],2);break;
    case 'latPulldown':case 'assistedPullUp':{
      s=[140,id==='latPulldown'?79:83-43*t];h=[140,s[1]+54];arms=pair(27+t*20,s[1]-30+52*t).map(([x,y],i)=>[[x,y],pair(38,id==='latPulldown'?15+t*58:15)[i]]);
      legs=pair(20,h[1]+23).map(([x,y])=>[[x,y],[x,y+27]]);rig=line([90,arms[0][1][1]],[190,arms[0][1][1]],4);stand=id==='latPulldown';break;
    }
    case 'cableFacePull':s=[119,63];h=[120,115];e=ease([155,65],[90,61]);w=ease([190,65],[121,43]);k=[124,150];a=[122,182];stand=false;rig=line(w,[253,55],2);break;
    case 'jumpingJack':s=[140,73-9*t];h=[140,119-9*t];stand=false;
      arms=[-1,1].map(z=>[30,59].map(r=>[140+z*(12+r*Math.sin(2.72*t)),s[1]+r*Math.cos(2.72*t)]));
      legs=pair(12+21*t,149-6*t).map(([x,y],i)=>[[x,y],pair(14+45*t,183-4*t)[i]]);break;
    case 'mountainClimber':case 'inclinePushUp':case 'forearmPlank':
      stand=false;feet=false;
      if(id==='inclinePushUp'){s=[84-13*t,62+34*t];h=[144-6*t,116+16*t];k=[185,150];a=[223,182];e=[84+18*t,97+20*t];w=[85,130];rig=line([29,136],[112,136],6)}
      else {s=[83,id==='forearmPlank'?144:118];a=[232,184];h=[153,(s[1]+184)/2];k=[193,(h[1]+184)/2];e=[83,id==='forearmPlank'?182:150];w=[id==='forearmPlank'?47:83,183];
        if(id==='mountainClimber')legs=[[k,a],[ease(k,[108,165]),ease(a,[146,184])]];}break;
    default:return '';
  }
  const head=[s[0]+(s[0]-h[0])*.35,s[1]+(s[1]-h[1])*.35];
  if(stand)rig+=line([h[0]-17,h[1]+10],[h[0]+23,h[1]+10],4)+line([h[0],h[1]+12],[h[0],193],4);
  if(!legs.length)legs=[[k,a]];if(!arms.length)arms=[[e,w]];
  return '<svg viewBox="0 0 280 215" role="img" aria-label="'+EX[id].name+'动作示意">'+line([22,floor],[258,floor],1,'#75864a')+rig+dot(head,11,body)+line(s,h,16)+
    legs.map(([k,a])=>line(h,k,11)+line(k,a,10)+dot(k)+dot(a)+(feet?line(a,[a[0]+13,id.includes('Calf')?187:a[1]+4],6):'')).join('')+
    arms.map(([e,w])=>line(s,e)+line(e,w)+dot(e)+dot(w)).join('')+line(s,h,2,accent)+dot(h)+dot(s)+'</svg>';
}
