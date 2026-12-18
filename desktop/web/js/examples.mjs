import {EX} from './library.mjs';
export const exampleIds = new Set([
  'pushup', 'press', 'lateralRaise', 'shoulderExtension', 'row', 'curl', 'hammerCurl', 'wristCurl',
  'wristExtension', 'overheadTricepsExtension', 'machineShoulderPress',
  'cableTricepsPushdown', 'lowCableCurl', 'squat', 'goblet',
  'deadlift', 'barbellSquat', 'lunge', 'calf',
]);

function pointAt([x, y], length, degrees) {
  const radians = degrees * Math.PI / 180;
  return [x + length * Math.cos(radians), y + length * Math.sin(radians)];
}

function exampleArm(shoulder, upperAngle, forearmAngle, options = {}) {
  const {upper = 32, lower = 29, hand = 7, handAngle = forearmAngle} = options;
  const elbow = pointAt(shoulder, upper, upperAngle);
  const wrist = pointAt(elbow, lower, forearmAngle);
  return {shoulder, elbow, wrist, grip: pointAt(wrist, hand, handAngle)};
}

// Find the joint between two fixed endpoints without changing the segment lengths.
function exampleJoint(start, end, proximal, distal, bend) {
  const [dx, dy] = [end[0] - start[0], end[1] - start[1]];
  const span = Math.hypot(dx, dy);
  const along = (proximal ** 2 - distal ** 2 + span ** 2) / (2 * span);
  const across = Math.sqrt(Math.max(0, proximal ** 2 - along ** 2)) * bend;
  return [
    start[0] + (along * dx - across * dy) / span,
    start[1] + (along * dy + across * dx) / span,
  ];
}

function supportedArm(shoulder, wrist, upper, lower, bend, handAngle = 0) {
  const elbow = exampleJoint(shoulder,wrist,upper,lower,bend);
  return {shoulder,elbow,wrist,grip:pointAt(wrist,8,handAngle)};
}

function reverseLungeExample(phase) {
  const stepTime = Math.min(1,phase / .48);
  const step = stepTime * stepTime * (3 - 2 * stepTime);
  const descent = Math.max(0,(phase - .48) / .52);
  const hip = [155 - 16 * step - 3 * descent,106 + 12 * step + 28 * descent];
  const shoulder = pointAt(hip,48,-86);
  const frontAnkle = [166,188];
  const clearance = 15 * Math.sin(Math.PI * step);
  const rearAnkle = [155 - 73 * step,188 - 10 * step - clearance];
  const frontKnee = exampleJoint(hip,frontAnkle,43,42,-1);
  const rearKnee = exampleJoint(hip,rearAnkle,43,42,-1);
  return {
    head:pointAt(shoulder,25,-90), shoulder, hip,
    legs:[[rearKnee,rearAnkle],[frontKnee,frontAnkle]],
    footprints:[
      [[rearAnkle[0]-4,rearAnkle[1] + 4],[rearAnkle[0]+12,192-clearance]],
      [[162,192],[180,192]],
    ],
    arms:[exampleArm(shoulder,85 - 12 * descent,82 - 45 * descent)],
  };
}

function exerciseExamplePose(exercise, phase) {
  const mix = (from,to) => from + (to - from) * phase;
  const front = ['press', 'machineShoulderPress', 'lateralRaise'].includes(exercise);
  const machine = exercise === 'machineShoulderPress';
  const wristExercise = ['wristCurl','wristExtension'].includes(exercise);
  const shoulder = [127,65];
  const hip = [124,114];
  const standing = {head:[126,40], shoulder, hip, legs:[[[123,150],[123,186]]]};
  const seated = {head:[124,76], shoulder:[125,101], hip:[125,148], legs:[[[163,148],[166,186]]]};
  const forearmStrength = {upper:32, lower:31};
  const armAt = (start, upperFrom, upperTo, lowerFrom, lowerTo, lengths) =>
    exampleArm(start, mix(upperFrom,upperTo), mix(lowerFrom,lowerTo), lengths);

  if (front) {
    const raisedToSides = exercise === 'lateralRaise';
    const center = 140;
    const rightShoulder = [155,raisedToSides ? 65 : 84];
    const right = raisedToSides
      ? armAt(rightShoulder, 79, 1, 85, 8, {hand:5})
      : armAt(rightShoulder, 15, -82, -91, -93, {hand:5});
    const left = Object.fromEntries(Object.entries(right).map(([joint,[x,y]]) => [joint,[2 * center - x,y]]));
    return {
      head:[center,raisedToSides ? 39 : 59],
      shoulder:[center,rightShoulder[1]],
      hip:[center,raisedToSides ? 114 : 143],
      legs:raisedToSides ? [[[126,149],[122,186]],[[154,149],[158,186]]]
        : [[[120,150],[120,186]],[[160,150],[160,186]]],
      front, arms:[left,right], station:raisedToSides ? null : machine ? 'machine' : 'backrest',
      load:machine ? 'machine' : 'frontDumbbell',
    };
  }

  if (wristExercise) {
    const palmUp = exercise === 'wristCurl';
    return {
      head:[97,80], shoulder:[104,106], hip:[95,149], legs:[[[133,150],[137,186]]],
      arms:[exampleArm([104,106], 38, 0, {
        upper:30, lower:31, hand:9, handAngle:mix(0,palmUp ? 38 : 46),
      })],
      station:'wristBench', load:'wristDumbbell',
    };
  }

  if (exercise === 'overheadTricepsExtension') {
    const workingShoulder = [129,106];
    return {
      ...seated, head:[129,81], shoulder:workingShoulder, hip:[129,148],
      uprightHead:true, station:'stool', load:'sideDumbbell',
      arms:[exampleArm(workingShoulder,-88,mix(-228,-88),{upper:43,lower:30,hand:7})],
    };
  }

  if (exercise === 'row') {
    const rowShoulder = [87,99];
    const palm = [63,144];
    return {
      head:[64,82], shoulder:rowShoulder, hip:[145,105],
      legs:[[[111,144],[150,144]],[[170,147],[176,186]]], station:'rowBench', load:'sideDumbbell',
      supportArm:supportedArm([83,103],palm,24,26,1),
      arms:[armAt([92,111],88,0,84,42,{upper:29,lower:27,hand:6})],
    };
  }

  if (exercise === 'lunge') return reverseLungeExample(phase);

  if (exercise === 'calf') {
    const ankle = pointAt([139,192],17,mix(-166,-118));
    const knee = pointAt(ankle,39,-91);
    const calfHip = pointAt(knee,42,-88);
    const calfShoulder = pointAt(calfHip,48,-88);
    return {
      head:pointAt(calfShoulder,25,-90), shoulder:calfShoulder, hip:calfHip,
      legs:[[knee,ankle]], footprints:[[[ankle[0]-4,ankle[1]+3],[139,192]]],
      arms:[exampleArm(calfShoulder,83,77)],
    };
  }

  if (exercise === 'deadlift') {
    const deadliftHip = [mix(117,150),mix(136,106.2)];
    const deadliftShoulder = pointAt(deadliftHip,48,mix(-25,-90));
    const sideAnkle = [151,188];
    const armAngle = Math.acos((164 - deadliftShoulder[0]) / 65) * 180 / Math.PI;
    const liftArm = exampleArm(deadliftShoulder,armAngle,armAngle,{upper:31,lower:27,hand:7});
    return {
      head:pointAt(deadliftShoulder,23,mix(-50,-90)), shoulder:deadliftShoulder, hip:deadliftHip,
      legs:[[exampleJoint(deadliftHip,sideAnkle,42,40,-1),sideAnkle]],
      arms:[liftArm], load:'barbell', bar:liftArm.grip, plateRadius:13.5,
    };
  }

  if (exercise === 'squat' || exercise === 'goblet' || exercise === 'barbellSquat') {
    const goblet = exercise === 'goblet';
    const barbell = exercise === 'barbellSquat';
    const ankle = [152,188];
    const knee = pointAt(ankle,39,mix(-93,-62));
    const movingHip = pointAt(knee,43,mix(-96,-176));
    const back = mix(-89,-66);
    const movingShoulder = pointAt(movingHip,48,back);
    const bar = [movingShoulder[0]+10,movingShoulder[1]-1];
    // The front-rack forearm is foreshortened in this side projection.
    const rackWrist = pointAt(bar,8,-40);
    const arms = [barbell ? supportedArm(movingShoulder,rackWrist,28,17,1,140)
      : goblet ? armAt(movingShoulder,69,55,-70,-70,{upper:26,lower:29,hand:6})
        : armAt(movingShoulder,83,-2,77,-8,{upper:31,lower:28,hand:6})];
    return {
      head:pointAt(movingShoulder,25,back + 3), shoulder:movingShoulder, hip:movingHip,
      legs:[[knee,ankle]], arms, bar, plateRadius:7,
      load:barbell ? 'barbell' : goblet ? 'sideDumbbell' : null,
    };
  }

  if (exercise === 'pushup') {
    const ankle = [48,179];
    const bodyPitch = mix(-21,-8);
    const knee = pointAt(ankle,41,bodyPitch);
    const movingHip = pointAt(knee,44,bodyPitch);
    const movingShoulder = pointAt(movingHip,53,bodyPitch);
    const palm = [185,190];
    return {
      head:pointAt(movingShoulder,25,bodyPitch - 11), shoulder:movingShoulder, hip:movingHip,
      legs:[[knee,ankle]], planted:true,
      arms:[supportedArm(movingShoulder,palm,32,30,1)],
    };
  }

  if (exercise === 'cableTricepsPushdown') {
    return {
      ...standing, station:'highPulley', load:'rope',
      arms:[armAt(shoulder,85,85,-15,80,{...forearmStrength,hand:6})],
    };
  }

  // The straight arm swings back and up behind the standing figure.
  if (exercise === 'shoulderExtension') {
    return {...standing, load:'sideDumbbell', arms:[armAt(shoulder,84,196,84,196,{upper:32,lower:29,hand:6})]};
  }

  const cable = exercise === 'lowCableCurl';
  const hammer = exercise === 'hammerCurl';
  return {
    ...standing, station:cable ? 'lowPulley' : null,
    load:cable ? 'cableBar' : hammer ? 'hammerEnd' : 'sideDumbbell',
    arms:[armAt(shoulder,84,84,82,-55,{...forearmStrength,hand:6})],
  };
}

export function renderExerciseExample(exercise, phase, compact) {
  const pose = exerciseExamplePose(exercise, Math.max(0,Math.min(1,phase)));
  const {head,shoulder,hip,legs,arms,supportArm,front,station,load,planted,footprints,bar,plateRadius,uprightHead} = pose;
  const light = document.documentElement.dataset.theme === 'light';
  const body = compact || light ? '#59635c' : '#abb5a8';
  const accent = compact || light ? '#648700' : '#BCF831';
  const hardware = '#A69DF9';
  const frame = '#7D8091';
  const line = (a,b,width,color,opacity = 1) =>
    `<path d="M${a.join(' ')}L${b.join(' ')}" stroke="${color}" stroke-width="${width}" stroke-linecap="round" opacity="${opacity}"/>`;
  const pad = (x,y,w,h,fill = frame) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="3" fill="${fill}"/>`;
  const circle = ([x,y],r,color) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${color}"/>`;
  const limb = (from,to,width) => line(from,to,width,body) + line(from,to,1.5,accent);
  const showWristJoint = load === 'wristDumbbell';
  const drawArm = ({shoulder,elbow,wrist,grip}) => {
    const arm = limb(shoulder,elbow,8) + limb(elbow,wrist,6) + line(wrist,grip,5,body);
    const joint = showWristJoint
      ? circle(wrist,4.8,body) + circle(wrist,2.4,accent)
      : circle(wrist,2.2,body);
    return arm + joint;
  };
  const frontDumbbell = ([x,y]) =>
    line([x - 10,y],[x + 10,y],3,hardware) +
    line([x - 9,y - 5],[x - 9,y + 5],5,hardware) +
    line([x + 9,y - 5],[x + 9,y + 5],5,hardware);
  const sideDumbbell = (grip, radius = 6.5) =>
    circle(grip,radius,hardware) + circle(grip,2.1,'#D9D4FF');

  let supports = '';
  const pulley = station === 'highPulley' ? [236,35] : [236,167];
  if (station === 'backrest' || station === 'machine') {
    supports = pad(122,91,36,64) + pad(105,152,70,7) + pad(136,159,8,28);
  }
  if (station === 'machine') {
    supports += line([52,186],[52,50],5,frame) + line([228,186],[228,50],5,frame) +
      line([47,186],[233,186],4,frame) + pad(219,117,18,37);
  }
  if (station === 'rowBench') {
    supports = pad(50,149,108,7) + pad(56,156,6,30) + pad(146,156,6,30);
  }
  if (station === 'wristBench') {
    supports = pad(122,128,36,7) + pad(149,135,7,51) + pad(75,156,49,6) + pad(91,162,6,24);
  }
  if (station === 'stool') {
    supports = pad(104,155,59,7) + pad(120,162,7,24);
  }
  if (station === 'highPulley' || station === 'lowPulley') {
    supports = line([248,187],[248,26],6,frame) + line([222,187],[263,187],4,frame) +
      pad(241,88,14,45) + line(pulley,[248,pulley[1]],4,frame) + circle(pulley,4,hardware);
  }

  let equipment = '';
  if (load === 'barbell') equipment = circle(bar,plateRadius,hardware);
  if (load === 'frontDumbbell') equipment = arms.map(arm => frontDumbbell(arm.grip)).join('');
  if (load === 'sideDumbbell') equipment = sideDumbbell(arms[0].grip);
  if (load === 'hammerEnd') equipment = sideDumbbell(arms[0].grip,5.5);
  if (showWristJoint) {
    const {wrist,grip} = arms[0];
    const knuckles = [wrist[0] + .65 * (grip[0] - wrist[0]), wrist[1] + .65 * (grip[1] - wrist[1])];
    equipment = circle(grip,5.4,hardware) + line(knuckles,grip,3.6,body);
  }
  if (load === 'machine') {
    equipment = arms.map(({grip},i) =>
      line([i ? 228 : 52,50],grip,3.5,hardware) +
      line([grip[0]-5,grip[1]],[grip[0]+5,grip[1]],5,hardware)).join('');
  }
  if (load === 'rope' || load === 'cableBar') {
    const [x,y] = arms[0].grip;
    const handle = [x + 11,y + (load === 'rope' ? -10 : 5)];
    equipment = line(pulley,handle,1.7,hardware) + (load === 'rope'
      ? line(handle,[x-3,y-3],2.5,hardware) + line(handle,[x+3,y+4],2.5,hardware)
      : line([x,y],handle,2,hardware) + circle([x,y],4.5,hardware));
  }

  const lowerBody = legs.map(([knee,ankle],i) => {
    const [x,y] = ankle;
    if (front) {
      // Feet pointing toward the viewer have centered toe caps in the front projection.
      const toe = `<ellipse cx="${x}" cy="191" rx="5.6" ry="3" fill="${body}"/>`;
      return limb(hip,knee,12) + limb(knee,ankle,8) + line([x,y],[x,191],6,body) + toe;
    }
    const offset = planted ? -10 : 11;
    const ground = y >= 186 ? 192 : y + 2;
    const [heel,toe] = footprints?.[i] ?? (planted
      ? [ankle,[ankle[0]+offset,192]]
      : [[ankle[0]-3,ground],[ankle[0]+offset,ground]]);
    const leg = limb(hip,knee,12) + limb(knee,ankle,8) +
      line(ankle,heel,5,body) + line(heel,toe,4,body);
    if (exercise === 'lunge') {
      if (i === 0) {
        return `<g opacity=".75">${limb(hip,knee,11)}${line(knee,ankle,8,body)}
          ${line(hip,knee,1.8,hardware)}${line(knee,ankle,1.8,hardware)}
          ${line(ankle,heel,4,body)}${line(heel,toe,4,body)}</g>`;
      }
      return leg + line([heel[0],194],[toe[0],194],2.3,accent);
    }
    return leg;
  }).join('');
  const upperBody = limb(shoulder,hip,16) + (front ? limb(arms[0].shoulder,arms[1].shoulder,8) : '');
  const headShape = uprightHead
    ? `<ellipse cx="${head[0]}" cy="${head[1]}" rx="10" ry="12" fill="${body}"/>`
    : circle(head,11,body);
  const viewLabel = load === 'barbell' ? '侧面' : '';
  return `<svg viewBox="0 0 280 215" role="img" aria-label="${EX[exercise].name}${viewLabel}动作示意">
    ${line([17,194],[263,194],1.4,accent,.45)}${supports}${supportArm ? drawArm(supportArm) : ''}
    ${lowerBody}${upperBody}${headShape}${arms.map(drawArm).join('')}${equipment}
  </svg>`;
}
