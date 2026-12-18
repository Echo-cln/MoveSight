import assert from 'node:assert/strict';
import {squatFrame,squatSummary} from '../web/js/squat-form.mjs';
import {raiseSummary} from '../web/js/arm-form.mjs';
import {formReview,FORM_ERRORS} from '../web/js/form-review.mjs';
import {SessionReference,REFERENCE_FEATURES} from '../web/js/form-calibration.mjs';
import weights from '../web/js/learned/form-weights.mjs';
import raiseWeights from '../web/js/learned/raise-weights.mjs';
import {expandRules} from '../web/js/feedback.mjs';
import {readFileSync} from 'node:fs';
// Synthetic landmarks only: the geometry is checked, not any human-video accuracy.
const points=o=>Array.from({length:33},(_,i)=>o[i]?{x:o[i][0],y:o[i][1],visibility:.95}:undefined);
const frontal=points({11:[.4,.25],12:[.6,.25],23:[.45,.5],24:[.55,.5],25:[.45,.72],26:[.55,.72],27:[.45,.94],28:[.55,.94],29:[.44,.96],30:[.56,.96],31:[.45,.985],32:[.55,.985]});
const kneesIn=points({11:[.4,.25],12:[.6,.25],23:[.45,.5],24:[.55,.5],25:[.5,.72],26:[.5,.72],27:[.45,.94],28:[.55,.94]});
const side=points({11:[.5,.25],12:[.5,.25],23:[.5,.5],24:[.5,.5],25:[.5,.72],26:[.5,.72],27:[.5,.94],28:[.5,.94],29:[.48,.96],30:[.48,.96],31:[.56,.97],32:[.56,.97]});
const lifted=points({11:[.5,.25],12:[.5,.25],23:[.5,.5],24:[.5,.5],25:[.5,.72],26:[.5,.72],27:[.5,.94],28:[.5,.94],29:[.48,.91],30:[.48,.91],31:[.56,.97],32:[.56,.97]});
const forward=points({11:[.5,.25],12:[.5,.25],23:[.5,.5],24:[.5,.5],25:[.6,.72],26:[.6,.72],27:[.5,.94],28:[.5,.94],29:[.48,.96],30:[.48,.96],31:[.56,.97],32:[.56,.97]});
let passed=0;
const check=(name,ok,detail='')=>{assert(ok,name+' '+detail);passed++;console.log('PASS',name,detail)};
const near=(a,b,t=.01)=>Number.isFinite(a)&&Math.abs(a-b)<t;
const frame=(p,base=null,aspect=1)=>squatFrame(p,aspect,base);

const stand=frame(frontal);
check('standing knees are not inward',near(stand.valgus,0,.02),'valgus '+stand.valgus?.toFixed(3));
check('standing torso is upright',near(stand.sideLean,0,.5)&&near(stand.hipTilt,0,1),'lean '+stand.sideLean?.toFixed(1)+'°');
const inside=frame(kneesIn,stand);
check('knees moving inward are measured',inside.valgus>.09&&inside.valgus<.14,'valgus '+inside.valgus?.toFixed(3));
check('a knee inward of its own ankle is measured',near(stand.kneeMedial,0,1e-9)&&inside.kneeMedial>.09&&inside.kneeMedial<.14,'kneeMedial '+inside.kneeMedial?.toFixed(3));
check('knees narrowing over the feet are measured against standing',stand.kneeSpan===null&&near(frame(frontal,stand).kneeSpan,0,1e-9)&&inside.kneeSpan>=1,'kneeSpan '+inside.kneeSpan?.toFixed(3));
const leaning=points({11:[.42,.23],12:[.62,.27],23:[.45,.5],24:[.55,.5],25:[.45,.72],26:[.55,.72],27:[.45,.94],28:[.55,.94]});
const lean=frame(leaning,stand);
check('a shoulder line that tilts is measured against standing',near(stand.shoulderTilt,0,1)&&Math.abs(lean.shoulderTilt)>5,'shoulderTilt '+lean.shoulderTilt?.toFixed(1)+'°');
const shifted=points({11:[.42,.25],12:[.52,.25],23:[.43,.5],24:[.53,.5],25:[.45,.72],26:[.55,.72],27:[.45,.94],28:[.55,.94]});
const shift=frame(shifted,stand);
check('a pelvis drifting sideways is measured',stand.lateralShift===null&&Math.abs(shift.lateralShift)>.02,'lateralShift '+shift.lateralShift?.toFixed(3));
check('a missing joint yields no guess',frame(points({23:[.45,.5],24:[.55,.5]})).valgus===null&&frame(null)===null&&frame(frontal,null,NaN)===null);
const sideStand=frame(side);
check('standing heels are not lifted',near(sideStand.heelRaise,0,.005)&&near(sideStand.kneeAhead,0,.005));
const heel=frame(lifted,sideStand),ahead=frame(forward,sideStand);
check('a lifted heel is measured',heel.heelRaise>.09&&heel.heelRaise<.14,'heelRaise '+heel.heelRaise?.toFixed(3));
check('the standing reference carries over',near(heel.standToeHeel[0],sideStand.standToeHeel[0],1e-9));
check('knees in front of the toes are measured',ahead.kneeAhead>.07&&ahead.kneeAhead<.11,'kneeAhead '+ahead.kneeAhead?.toFixed(3));
check('knees behind the toes do not count',near(frame(side,sideStand).kneeAhead,0,1e-9));
const scale=(p,k)=>p.map(q=>q?{x:.5+(q.x-.5)*k,y:.5+(q.y-.5)*k,visibility:q.visibility}:q);
check('standing closer or further changes nothing',near(frame(scale(kneesIn,1.3)).valgus,inside.valgus,1e-9)&&near(frame(scale(lifted,1.3),frame(scale(side,1.3))).heelRaise,heel.heelRaise,1e-9));

const summary=squatSummary([sideStand,null,heel,ahead,sideStand],sideStand);
check('a repetition keeps its largest deviation',near(summary.heelRaise,heel.heelRaise,1e-9)&&near(summary.kneeAhead,ahead.kneeAhead,1e-9)&&summary.frames===4);
check('the summary carries every deviation',['valgus','kneeMedial','kneeSpan','sideLean','shoulderTilt','hipTilt','lateralShift','heelRaise','kneeAhead'].every(k=>k in summary));
assert.equal(squatSummary([],null).heelRaise,null);
assert.equal(squatSummary(null).valgus,null);
check('an empty repetition has no deviations',true);

// Without a trained model every deviation is unscored; nothing is invented.
const plain=formReview(summary,80,null,{id:'none',errors:{}});
check('untrained model leaves every deviation unscored',plain.checks.length===5&&plain.checks.every(c=>c.status==='unscored'));
// The shipped models are trained on the person's own earlier repetitions: without them they wait.
const shipped=formReview(summary,80,null);
check('shipped models wait for the person\'s reference',shipped.checks.filter(c=>c.status==='warming').length===4&&shipped.model.startsWith('squat-form-rehab26'));
assert.equal(formReview(null,0),null);
check('an empty repetition has no deviations',true);

// With a model, the viewing range decides whether a deviation can be scored at all. Each
// section swaps in only the models it talks about.
const shippedErrors=weights.errors;
weights.errors={ERR_KNEES_INSIDE:{features:['valgus'],mean:[0],scale:[.05],coef:[4],bias:-2,threshold:.75,clear:.4,band:[0,45]}};
try{
  const frontalView=formReview(summary,10),sideView=formReview(summary,80);
  check('frontal view scores knee valgus',frontalView.checks[0].status==='scored'&&Number.isFinite(frontalView.checks[0].score));
  check('side view does not score knee valgus',sideView.checks[0].status==='view',sideView.checks[0].status);
  check('heel and knee-forward stay unscored without their models',frontalView.checks[2].status==='unscored'&&sideView.checks[3].status==='unscored');
  const strong=formReview({valgus:.2,frames:5},10).checks[0];
  check('a large inward knee reads as likely',strong.verdict==='likely',strong.score+' '+strong.verdict);
  const small=formReview({valgus:0,frames:5},10).checks[0];
  check('a neutral knee reads as clear',small.verdict==='clear',small.score+' '+small.verdict);
  check('an unknown view angle still scores but says so',formReview({valgus:.2,frames:5},null).checks[0].status==='uncheckedView');
}finally{weights.errors=shippedErrors}

// The person's own earlier repetitions. These are the numbers training/form_train.py computes
// for the same history: what the models were fitted on is what they are given.
const reference=new SessionReference(8);
for(const drop of [.30,.32,.31,.29,.33,.30,.31,.30])reference.observe({drop});
check('nothing is read before the warm-up',new SessionReference(8).relative({drop:.2})===null);
check('a feature is read in the spreads of the person',near(reference.relative({drop:.2}).values.drop,-6.8852459,1e-5)&&near(reference.relative({drop:.35}).values.drop,2.9508197,1e-5));
check('a missing feature is not invented',reference.relative({valgus:.1})===null&&reference.relative(null)===null);
const flat=new SessionReference(8);
for(const heelRaise of [0,.001,0,0,.002,0,.001,0])flat.observe({heelRaise});
check('a feature that hardly moves keeps a floor',near(flat.relative({heelRaise:.05}).values.heelRaise,50,1e-6),flat.relative({heelRaise:.05}).values.heelRaise);

// A model over relative features waits for that reference, and one that sees from everywhere
// needs no view estimate.
weights.errors={
  ERR_SHALLOW_SQUAT:{features:['drop'],relative:['drop'],mean:[0],scale:[1],coef:[-1],bias:0,threshold:.8,clear:.6,band:[0,91],flag:true},
  ERR_KNEES_FORWARD:{features:['kneeAhead'],mean:[0],scale:[.1],coef:[1],bias:0,threshold:.5,clear:.3,band:[38,91],flag:false}
};
try{
  const waiting=formReview({drop:.2,frames:5},null,null).checks[4];
  check('without a reference a relative deviation is not scored',waiting.status==='warming');
  const ready=formReview({drop:.2,frames:5},null,{values:{drop:-6.885},repetitions:8});
  check('against the reference a shallow squat reads as likely',ready.checks[4].status==='scored'&&ready.checks[4].verdict==='likely'&&ready.checks[4].flag&&ready.repetitions===8);
  check('a deviation visible from everywhere needs no view estimate',ready.checks[4].status==='scored');
  check('close to the person it reads as clear',formReview({drop:.35,frames:5},null,{values:{drop:.2},repetitions:8}).checks[4].verdict==='clear');
  const note=formReview({kneeAhead:.3,drop:.3,frames:5},80,null).checks[3];
  check('a model marked not to accuse says so',note.verdict==='likely'&&note.flag===false);
  check('outside its viewing range it is not scored',formReview({kneeAhead:.3,frames:5},10,null).checks[3].status==='view');
}finally{weights.errors=shippedErrors}

// A deviation can be corrected only where its model was trained to see it: the rule table has
// to name every camera position that the model's viewing range touches, and no other.
const appSource=readFileSync(new URL('../web/js/app.js',import.meta.url),'utf8');
const appViews=id=>appSource.match(new RegExp("id: '"+id+"'[\\s\\S]*?views: \\[([^\\]]*)\\]"))[1].match(/front|side|oblique/g);
const table={squat:['squat_depth','squat_knee'].map(id=>({id,views:['front','side','oblique'].filter(v=>appViews(id).includes(v))})),pushup:[],goblet:[],barbellSquat:[]};
expandRules(table);
const POSITION={front:[0,30],oblique:[30,60],side:[60,90]};
for(const [exercise,models] of [['squat',weights],['lateralRaise',raiseWeights]])
  for(const [error,cue] of FORM_ERRORS[exercise]){
    const [low,high]=models.errors[error].band;
    const visible=Object.keys(POSITION).filter(v=>{const [a,b]=POSITION[v];return Math.min(b,high)>Math.max(a,low)}).sort().join();
    const named=table[exercise].find(r=>r.id===cue).views.sort().join();
    check('the '+cue+' rule names the camera positions its model covers',named===visible,cue+' '+named+' / '+low+'–'+high);
  }
// The raise's models were fitted on every recorded person and judge nobody they were not
// checked on: a model that could not keep its accusations low stays a note.
check('the raise models share the warm-up of the squat models',raiseWeights.warmup===weights.warmup,raiseWeights.warmup);
check('a model that accuses too many correct raises stays a note',raiseWeights.errors.ERR_ARM_FORWARD.flag===false&&Object.entries(raiseWeights.errors).filter(([e])=>e!=='ERR_ARM_FORWARD').every(([,m])=>m.flag!==false));
check('every shipped raise model records what it achieved on a person it was not fitted on',Object.values(raiseWeights.errors).every(m=>Number.isFinite(m.leftOut?.auc)&&Number.isFinite(m.threshold)&&m.features.length===m.coef.length&&m.features.length===m.mean.length));
// A model scores only what the session keeps: a feature it reads against the person that the
// reference does not list is never standardised, and the model silently never scores.
const summaries={squat:squatSummary([]),lateralRaise:raiseSummary([])};
check('every feature a shipped model reads against the person is kept by the reference',[['squat',weights],['lateralRaise',raiseWeights]].every(([exercise,models])=>Object.values(models.errors).every(m=>m.relative.every(f=>REFERENCE_FEATURES[exercise].includes(f)))),'');
check('and every other feature is measured by its exercise',[['squat',weights],['lateralRaise',raiseWeights]].every(([exercise,models])=>Object.values(models.errors).every(m=>m.features.every(f=>REFERENCE_FEATURES[exercise].includes(f)||f in summaries[exercise]))),'');
check('the shipped head model reads the head\'s offset from the world landmarks',raiseWeights.errors.ERR_HEAD_TO_SIDE.features.includes('headSide')&&raiseWeights.errors.ERR_HEAD_TO_SIDE.relative.includes('headSide'),raiseWeights.errors.ERR_HEAD_TO_SIDE.features.join(','));
console.log('PASS',passed,'form checks');
