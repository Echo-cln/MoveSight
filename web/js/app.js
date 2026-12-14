
(()=>{'use strict';const $=id=>document.getElementById(id);const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));const EX={
  squat: {
    name: "徒手深蹲",
    en: "BODYWEIGHT SQUAT",
    category: "下肢",
    type: "bodyweight",
    desc: "股四头肌、臀大肌",
    tips: [
      "起始：双脚自然站稳，脚掌保持接触地面。",
      "下蹲：髋膝共同屈曲，下降到大腿接近水平的本版参考位置。",
      "完成：保持足底支撑，平稳回到站立。",
    ],
    view: "正侧面看髋膝下降幅度与足跟，正面补看膝盖相对双脚的轨迹。",
    error: "同版本下蹲幅度不足",
    cue: "保持足底稳定，放慢下蹲，按所选参考版本在可控范围内练习。",
  },
  pushup: {
    name: "标准俯卧撑",
    en: "PUSH-UP",
    category: "上肢",
    type: "bodyweight",
    desc: "胸大肌 · 肱三头肌、三角肌前束协同",
    tips: [
      "起始：双手和脚尖撑地，伸臂支撑，肩、髋、踝大致成线。",
      "下放：屈肘，胸和髋同步下降，降至胸部接近地面的本版参考位置。",
      "完成：平稳推起，肩和髋同步回到伸臂支撑位。",
    ],
    view: "正侧面看下放幅度和肩、髋、踝排列，斜前面补看双肘路径。",
    error: "身体排列偏离",
    cue: "放慢下放和推起速度，让胸与髋同步移动。",
  },
  lunge:{name:'反向弓步',en:'REVERSE LUNGE',desc:'下肢力量 · 单侧稳定',type:'bodyweight',tips:['后撤一步，保持前脚稳定。','屈髋屈膝下降，平稳回到站立。','左右交替，保持躯干稳定。'],view:'侧面观察髋膝幅度；正面观察左右稳定。',error:'前膝轨迹偏离',cue:'缩小步幅，保持前膝与脚尖方向一致。'},
  bridge:{name:'臀桥',en:'GLUTE BRIDGE',desc:'臀部 · 髋部伸展',type:'bodyweight',tips:['仰卧屈膝，双脚踩稳。','收紧臀部抬起髋部。','缓慢下降，不用腰部过度代偿。'],view:'侧面观察肩、髋、膝排列。',error:'腰部过度伸展',cue:'收紧核心，抬髋至自然直线即可。'},
  deadbug:{name:'死虫式',en:'DEAD BUG',desc:'核心 · 对侧控制',type:'bodyweight',tips:['仰卧，髋膝保持自然弯曲。','交替伸展对侧手脚。','控制幅度，避免腰部明显离地。'],view:'侧面观察躯干与肢体控制。',error:'躯干失稳',cue:'减小伸展幅度，保持躯干稳定。'},
  calf:{name:'站姿提踵',en:'CALF RAISE',desc:'小腿力量 · 平衡',type:'bodyweight',tips:['双脚稳定站立。','缓慢抬起脚跟，保持平衡。','控制下降，必要时扶稳。'],view:'侧面观察踝关节活动幅度。',error:'下降过快',cue:'放慢下降速度，保持足部稳定。'},
  curl: {
    name: "哑铃弯举",
    en: "DUMBBELL CURL",
    category: "上肢",
    type: "dumbbell",
    desc: "肱二头肌 · 肱肌协同",
    tips: [
      "起始：站稳，双手持铃自然下垂，掌心向前，手腕与前臂大致对齐。",
      "弯举：保持上臂相对稳定，屈肘把哑铃举近肩部。",
      "完成：受控下放至接近伸肘的起始位。",
    ],
    view: "侧面看上臂前摆和躯干后仰，斜前近景核对掌心方向。",
    error: "躯干借力摆动",
    cue: "减轻重量，让上臂留在身体两侧，慢慢还原。",
  },
  press: {
    name: "哑铃肩推",
    en: "SEATED DUMBBELL SHOULDER PRESS",
    category: "上肢",
    type: "dumbbell",
    desc: "三角肌前束和中束 · 肱三头肌协同",
    tips: [
      "起始：坐在有靠背的凳上，脚掌踏地，双哑铃位于肩侧，手腕和前臂大致对齐。",
      "推举：两侧同步上推至手臂接近伸直，躯干保持稳定。",
      "完成：控制哑铃降回肩侧。",
    ],
    view: "斜前面看双手、双肘和推举节奏，侧面看躯干是否明显后仰。",
    error: "推举时躯干明显后仰",
    cue: "双脚踩稳，减轻重量，保持躯干稳定后再推举。",
  },
  row: {
    name: "单臂哑铃划船",
    en: "ONE-ARM DUMBBELL ROW",
    category: "上肢",
    type: "dumbbell",
    desc: "背阔肌 · 上背与肘屈肌协同",
    tips: [
      "起始：一侧手和同侧膝撑凳，对侧手持铃自然下垂，躯干由髋前倾。",
      "拉起：工作侧肘沿躯干侧向后拉，哑铃靠近躯干，肩髋保持稳定。",
      "完成：受控下放至工作臂自然下垂，换侧时重新检查支撑。",
    ],
    view: "由持铃侧斜后方拍摄，画面同时包含肩、髋、肘和哑铃，记录工作侧。",
    error: "躯干旋转借力",
    cue: "稳住支撑点，减轻重量，让工作侧肘沿躯干侧向后拉。",
  },
  goblet: {
    name: "高脚杯深蹲",
    en: "DUMBBELL GOBLET SQUAT",
    category: "下肢",
    type: "dumbbell",
    desc: "股四头肌、臀大肌 · 躯干稳定",
    tips: [
      "起始：双手持一只哑铃贴近胸前，双脚站稳，手肘自然向下。",
      "下蹲：髋膝共同屈曲，降至大腿接近水平的本版参考位置，负重保持靠近胸口。",
      "完成：脚掌维持支撑，持铃平稳回到站立。",
    ],
    view: "侧面看深度和足跟，斜前面补看持铃位置，正面补看膝与脚的方向。",
    error: "负重明显离胸",
    cue: "减轻重量，保持哑铃贴近胸口，再控制下蹲和站起。",
  },
  deadlift:{name:'杠铃硬拉',en:'BARBELL DEADLIFT',desc:'后链力量 · 髋铰链',type:'barbell',tips:['先掌握髋铰链并选择适当重量。','杠铃贴近身体，保持背部稳定。','平稳起身和还原，必要时由教练指导。'],view:'侧面观察髋、肩和杠铃路径。',error:'杠铃远离身体',cue:'降低重量，让杠铃靠近身体并保持稳定。'},
  barbellSquat:{name:'杠铃深蹲',en:'BARBELL SQUAT',desc:'下肢力量 · 前蹲示范',type:'barbell',tips:['使用安全架，让杠铃放在肩前，抬肘托住杠铃。','保持稳定站姿，控制髋膝运动。','在安全范围内完成下蹲与起身。'],view:'侧面观察杠铃路径、下蹲幅度和脚部支撑。',error:'躯干稳定不足',cue:'减轻重量，先保持稳定的动作轨迹。'},
  lateralRaise: {
    name: "哑铃侧平举",
    en: "DUMBBELL LATERAL RAISE",
    category: "上肢",
    type: "dumbbell",
    desc: "三角肌中束",
    tips: [
      "起始：站稳，双哑铃自然垂于体侧，肘微屈。",
      "抬举：双上臂向两侧抬至接近肩高的本版参考位置，保持肘部微屈。",
      "完成：控制双臂回落至体侧。",
    ],
    view: "正面看两侧高度、耸肩和躯干摆动，斜前面补看抬臂方向。",
    error: "借躯干摆动抬起哑铃",
    cue: "减轻重量，站稳后用上臂带动哑铃，控制回落。",
  },
  hammerCurl: {
    name: "哑铃锤式弯举",
    en: "DUMBBELL HAMMER CURL",
    category: "上肢",
    type: "dumbbell",
    desc: "肱肌、肱桡肌 · 肱二头肌协同",
    tips: [
      "起始：站稳，双臂自然下垂，双手中立握、掌心相对。",
      "弯举：保持握向屈肘举起，上臂贴近体侧。",
      "完成：保持中立握，受控下放至双臂自然下垂。",
    ],
    view: "斜前近景同时拍到肘、手腕和哑铃。握向遮挡时只核对可见的屈肘和躯干动作。",
    error: "弯举中掌心转向前方",
    cue: "让两手掌心保持相对，减轻重量后重新练习。",
  },
  wristCurl: {
    name: "哑铃腕屈举",
    en: "DUMBBELL WRIST CURL",
    category: "上肢",
    type: "dumbbell",
    desc: "腕屈肌群",
    tips: [
      "起始：前臂撑凳，掌心向上，手伸出凳沿，手腕处于中立位。",
      "下放：保持前臂贴稳，缓慢向手背方向伸腕下放。",
      "完成：以腕屈把哑铃带回中立位，前臂保持贴稳。",
    ],
    view: "侧面近景拍全前臂、手腕与手，另从斜上方核对掌心方向。",
    error: "抬前臂代替腕部运动",
    cue: "将前臂贴稳，减轻重量，只让手腕活动。",
  },
  wristExtension: {
    name: "哑铃腕伸举",
    en: "DUMBBELL WRIST EXTENSION",
    category: "上肢",
    type: "dumbbell",
    desc: "腕伸肌群",
    tips: [
      "起始：前臂撑凳，掌心向下，手伸出凳沿，手腕处于中立位。",
      "下放：保持前臂贴稳，缓慢屈腕下放。",
      "完成：伸腕带动手背抬回中立位，前臂保持贴稳。",
    ],
    view: "侧面近景拍清手背抬起和前臂位置，斜上方补看掌心方向。",
    error: "抬肘借力带动哑铃",
    cue: "将前臂贴稳，减轻重量，控制手背抬起和回落。",
  },
  overheadTricepsExtension: {
    name: "哑铃过头臂屈伸",
    en: "DUMBBELL OVERHEAD TRICEPS EXTENSION",
    category: "上肢",
    type: "dumbbell",
    desc: "肱三头肌",
    tips: [
      "起始：坐稳，双手持一只哑铃于头后上方，上臂大致向上、肘屈曲。",
      "伸肘：保持上臂相对稳定，将哑铃推至头顶上方。",
      "完成：缓慢屈肘，受控回到头后起始位。",
    ],
    view: "正侧面看上臂摆动和躯干后仰，斜前面补看双肘。",
    error: "上臂大幅前后摆动",
    cue: "减轻重量，让上臂保持相对稳定，动作集中在屈伸肘。",
  },
  machineShoulderPress: {
    name: "坐姿器械肩推",
    en: "MACHINE SHOULDER PRESS",
    category: "上肢",
    type: "machine",
    desc: "三角肌前束和中束 · 肱三头肌协同",
    tips: [
      "起始：按器械说明调座椅，使手柄起点接近肩侧，双脚踩稳、背部有支撑。",
      "推举：双手平稳将手柄向上推至手臂接近伸直。",
      "完成：受控回到肩侧起点。同版本对照使用相同器械、握把和座椅档位。",
    ],
    view: "斜前面拍到双手柄全程，侧面看躯干是否明显后仰或臀部离座。",
    error: "推起时臀部离座",
    cue: "核对座椅高度和负重，保持背部和臀部稳定后再推举。",
  },
  cableTricepsPushdown: {
    name: "绳索肱三头肌下压",
    en: "CABLE ROPE TRICEPS PUSHDOWN",
    category: "上肢",
    type: "cable",
    desc: "肱三头肌",
    tips: [
      "起始：面向高位滑轮站稳，双手握绳索，上臂靠近体侧，肘屈曲。",
      "下压：保持上臂相对稳定，伸肘将绳索压至肘接近伸直。",
      "完成：受控屈肘，将绳索放回起始高度。",
    ],
    view: "侧面同时看肘角、上臂摆动和躯干是否借力，斜前面补看两侧手的回程。",
    error: "用躯干下压或上臂明显摆动",
    cue: "减轻重量，站稳，让上臂留在体侧并控制回程。",
  },
  lowCableCurl: {
    name: "低位绳索弯举",
    en: "LOW CABLE CURL",
    category: "上肢",
    type: "cable",
    desc: "肱二头肌 · 肱肌协同",
    tips: [
      "起始：面向低位滑轮站稳，双手掌心向上握短杆，手臂接近伸直。",
      "弯举：保持上臂相对稳定，屈肘把短杆拉近胸前。",
      "完成：缓慢下放短杆至起始位，保持躯干稳定。",
    ],
    view: "侧面看屈肘、上臂前摆和躯干后仰，斜前面看双腕与短杆。",
    error: "借后仰或上臂前摆拉起短杆",
    cue: "减轻重量，让上臂保持在体侧，控制还原。",
  },
};
const referenceStandards = {
  inclinePushUp: {
    name: "手撑高位俯卧撑",
    en: "INCLINE PUSH-UP",
    category: "躯干 · 胸部",
    type: "bodyweight",
    desc: "胸大肌 · 肱三头肌、三角肌前束协同",
    tips: [
      "起始：双手撑住固定、不会滑动的高台边缘，脚尖着地，伸臂斜支撑，肩、髋、踝大致成线。",
      "下放：屈肘让胸与髋同步向支撑面靠近，胸部到达本版参考低点。",
      "完成：平稳推回起始的伸臂斜支撑，肩与髋一同移动。",
    ],
    reference: "记录台面高度和脚的位置；参考与练习使用同一支撑高度和练法。",
    view: "正侧面拍全肩、肘、髋、踝及高台边缘，观察下放深度与身体排列；斜前面补看双肘。",
    error: "只低头接近高台，或抬臀、塌腰使肩髋不同步",
    cue: "先稳住斜支撑，再让胸和髋一起下放、一起推起。",
  },
  machineChestPress: {
    name: "坐姿器械推胸",
    en: "SEATED MACHINE CHEST PRESS",
    category: "躯干 · 胸部",
    type: "machine",
    desc: "胸大肌 · 三角肌前束、肱三头肌协同",
    tips: [
      "起始：按器械说明调座椅，手柄起点接近胸部中段；双脚踏稳，臀部坐实，背部靠住靠垫。",
      "推起：从屈肘位同步推送双手柄至手臂接近伸直，手腕与前臂大致对齐。",
      "完成：控制手柄回到本版的屈肘起点，臀部和背部保持支撑。",
    ],
    reference: "记录器械型号、座椅档位、握把和起始挡位；轨迹不同的机型分别建参考。",
    view: "斜前面看双手柄和双肘轨迹，侧面补看臀部是否离座及背部是否明显离垫。",
    error: "双侧推送明显不同步，或身体前冲、臀部离座",
    cue: "核对座椅和负重，坐稳后同步推送，慢慢回位。",
  },
  machineChestFly: {
    name: "坐姿器械夹胸",
    en: "SEATED MACHINE CHEST FLY",
    category: "躯干 · 胸部",
    type: "machine",
    desc: "胸大肌 · 三角肌前束协同",
    tips: [
      "起始：选用手握式夹胸机，坐靠稳定，双臂在设定的展开位置，肘微屈。",
      "合拢：双上臂同时向胸前合拢，肘角大致保持，躯干不随手柄前冲。",
      "完成：控制双臂回到所选展开起点，保持背部有支撑。",
    ],
    reference: "记录座椅和展开挡位，使用相同握把；前臂垫式夹胸另建参考。",
    view: "正面看双臂合拢轨迹与对称性，侧面补看肘角变化和躯干前冲。",
    error: "屈伸肘代替上臂合拢，或借躯干前冲",
    cue: "缩小展开范围或减轻负重，维持肘部微屈，让上臂带动手柄。",
  },
  supineCrunch: {
    name: "仰卧卷腹",
    en: "SUPINE CRUNCH",
    category: "躯干 · 腹部",
    type: "bodyweight",
    desc: "腹直肌",
    tips: [
      "起始：屈膝仰卧、双脚平放；采用抱胸或轻扶头侧的其中一种手位。",
      "卷起：胸廓向骨盆方向卷起，肩胛按参考离垫，腰部保持贴垫或稳定。",
      "完成：受控放下上背和肩部，回到仰卧起点。",
    ],
    reference: "同版参考使用相同手位；以肩胛离垫为阶段标志，区分肩离垫的卷腹和坐起。",
    view: "正侧面同时拍到头、肩、躯干及垫面，观察肩胛起落和腰部是否出现明显代偿。",
    error: "拉头借力、借惯性坐起或快速落回",
    cue: "放松颈部，缩小抬起幅度，让胸廓卷起后慢慢回落。",
  },
  reverseCrunch: {
    name: "反向卷腹",
    en: "REVERSE CRUNCH",
    category: "躯干 · 腹部",
    type: "bodyweight",
    desc: "腹直肌 · 腹壁协同稳定",
    tips: [
      "起始：仰卧，双腿抬起、髋膝屈曲，手臂置于体侧稳定支撑。",
      "卷起：骨盆向胸廓方向卷起，髋部轻抬离垫，膝角大致保持。",
      "完成：受控把骨盆放回垫面，双腿回到既定的屈髋屈膝位置。",
    ],
    reference: "以可见的骨盆卷起和还原为参考，双腿单独摆动不构成本版完整动作。",
    view: "正侧面拍全骨盆、双膝及垫面，区分髋部离垫与单纯膝盖接近胸部。",
    error: "快速甩腿，骨盆几乎没有卷起",
    cue: "减慢腿部运动，让骨盆带动髋部轻抬，再控制回落。",
  },
  forearmPlank: {
    name: "前臂平板支撑",
    en: "FOREARM PLANK",
    category: "躯干 · 腹部",
    type: "bodyweight",
    desc: "腹壁肌群 · 躯干抗伸展",
    tips: [
      "进入：双前臂和脚尖撑地，双肘大致位于肩下方，抬起髋膝。",
      "保持：肩、髋、踝大致成线，继续自然呼吸，避免髋部持续下沉或抬高。",
      "退出：任务结束后受控落膝或放回髋部。",
    ],
    reference: "记录姿态稳定后的有效保持时间；进入和退出单列。",
    view: "正侧面全身入镜，肩、肘、髋、踝及垫面可见，观察躯干线是否随时间偏离。",
    error: "保持中髋部持续下沉、抬高或支撑失稳",
    cue: "调整至能稳定保持的位置；需要时缩短保持时长或另选跪姿版本。",
  },
  deadbug: {
    name: "死虫式",
    en: "DEAD BUG",
    category: "躯干 · 腹部",
    type: "bodyweight",
    desc: "腹壁肌群 · 对侧肢体控制",
    tips: [
      "起始：仰卧，双臂指向上方，双侧髋膝屈曲抬起，骨盆稳定。",
      "伸展：一侧手臂向头侧、对侧腿向远端伸展，保持躯干稳定，在腰部明显拱起前结束伸展。",
      "完成：两肢受控返回起始位，再换对角侧。左右各完整伸出并还原一次构成一个双侧周期。",
    ],
    reference: "以对侧伸展为本版，记录可控伸展范围；仅动腿或仅动手臂时另建参考。",
    view: "斜侧面拍全双手、双脚与骨盆，核对对侧顺序；侧面补看腰部和骨盆稳定。",
    error: "同侧手腿一起移动，或伸展时骨盆明显旋转",
    cue: "降低速度，先确认对侧配合，缩小伸展幅度后再练。",
  },
  machineCrunch: {
    name: "坐姿器械卷腹",
    en: "SEATED MACHINE CRUNCH",
    category: "躯干 · 腹部",
    type: "machine",
    desc: "腹直肌 · 腹壁协同",
    tips: [
      "起始：按器械说明调座椅及衬垫，坐稳，从躯干稳定且器械受控的位置开始。",
      "卷起：胸廓向骨盆方向卷起，手与器械维持所需接触，避免用手臂单独拉动。",
      "完成：控制躯干和器械一起回到起始位置，保持骨盆在本版参考支撑位。",
    ],
    reference: "记录座椅、衬垫位置及器械结构；若器械同时带动腿部，使用该机型对应的参考。",
    view: "侧面拍清胸廓、骨盆和衬垫，观察两者相对运动，区分躯干屈曲和拉握把。",
    error: "手臂拉动衬垫，或以躯干整体摆动代替卷腹",
    cue: "减轻负重，坐稳后让胸廓向骨盆方向卷起，再缓慢回位。",
  },
  seatedCableRow: {
    name: "坐姿绳索划船",
    en: "SEATED CABLE ROW",
    category: "躯干 · 背部",
    type: "cable",
    desc: "背阔肌、上背肌群 · 肘屈肌协同",
    tips: [
      "起始：低位滑轮配双手中立握把，双脚踏稳、膝自然微屈，双臂向前伸，坐姿稳定。",
      "拉回：双肘向后，手柄到达下胸或上腹的本版参考落点，躯干角度基本稳定。",
      "完成：受控伸臂，把手柄还到起点。",
    ],
    reference: "记录握把类型和手柄参考落点，同版使用相同握法和轨迹。",
    view: "侧面同时拍到躯干、手柄和双肘，斜前面补看左右拉回是否同步。",
    error: "躯干大幅前后摆动借力，或快速放回手柄",
    cue: "稳住坐姿并减轻负重，让双肘带动拉回，回程减速。",
  },
  latPulldown: {
    name: "坐姿高位下拉",
    en: "SEATED LAT PULLDOWN",
    category: "躯干 · 背部",
    type: "cable",
    desc: "背阔肌 · 上背与肘屈肌协同",
    tips: [
      "起始：坐稳并调好大腿压垫，双手正握横杆，手臂在上方接近伸直。",
      "下拉：双肘向下带动横杆到上胸前参考位置，维持起始躯干角度，避免大幅后仰借力。",
      "完成：控制横杆向上返回，回到双臂接近伸直的起始位。",
    ],
    reference: "本版用横杆正握做胸前下拉；记录握距和拉至胸前的参考落点。",
    view: "斜前面拍完整横杆和双肘，侧面补看躯干后仰、拉杆落点和回程。",
    error: "大幅后仰借力，或横杆离开胸前路径",
    cue: "减轻负重，稳住坐姿，让肘向下带动横杆沿胸前路径移动。",
  },
  assistedPullUp: {
    name: "器械辅助引体向上",
    en: "MACHINE-ASSISTED PULL-UP",
    category: "躯干 · 背部",
    type: "machine",
    desc: "背阔肌 · 肘屈肌和上背协同",
    tips: [
      "起始：按器械说明设置辅助，选择膝托或脚踏版本，双手正握，手臂接近伸直。",
      "拉起：向下带肘，把身体拉到下巴接近或越过横杆的本版参考位置，头颈姿势保持自然。",
      "完成：控制身体下放，回到手臂接近伸直的位置，支撑按所选器械方式维持。",
    ],
    reference: "记录器械、辅助档位、握距及膝托或脚踏版本；顶部位置需拍到下巴和横杆，或人工核对。",
    view: "正面看双侧同步，侧面补看摆动和顶部位置；将横杆与辅助平台纳入画面。",
    error: "摆动借力或伸颈代替拉起高度",
    cue: "调到能控制全程的辅助档位，让身体由屈肘拉起，回程减速。",
  },
  cableFacePull: {
    name: "绳索面拉",
    en: "CABLE ROPE FACE PULL",
    category: "躯干 · 背部",
    type: "cable",
    desc: "三角肌后束、上背肌群 · 肩外旋肌协同",
    tips: [
      "起始：将滑轮设在面部附近，面向器械稳定站立，握绳两端，双臂向前伸。",
      "拉开：屈肘将绳索拉向面部，两手分向脸部两侧，躯干基本稳定。",
      "完成：缓慢伸臂还原，绳索受控回到起点。",
    ],
    reference: "记录滑轮高度、绳索类型与手在脸部两侧的参考落点。",
    view: "斜前面看绳索、双手与肘的终点，侧面补看后仰和前后摆动。",
    error: "后仰拉动绳索，或手柄落点明显低于参考位置",
    cue: "站稳并减轻负重，将两端向脸侧分开，控制回程。",
  },
  jumpingJack: {
    name: "开合跳",
    en: "JUMPING JACK",
    category: "全身协调",
    type: "bodyweight",
    desc: "上肢与下肢协同 · 跳跃节奏",
    tips: [
      "起始：自然并脚站立，双臂置于体侧。",
      "打开：双脚跳开时双臂从体侧向上抬，落地受控，脚距和抬臂高度按本版参考。",
      "闭合：跳回并脚时双臂同步落回体侧，完成一次开与合。",
    ],
    reference: "本版为双脚跳跃式，迈步式另建参考；参照双臂与双脚开合的同步关系。",
    view: "正面全身入镜，头顶和脚两侧留出空间，观察抬臂高度、脚距和开合时序。",
    error: "双臂和双脚明显不同步，或开合幅度明显偏离所选参考",
    cue: "先降低节奏，把跳开与抬手、跳回与落手分别配合起来。",
  },
  mountainClimber: {
    name: "登山跑",
    en: "MOUNTAIN CLIMBER",
    category: "全身协调",
    type: "bodyweight",
    desc: "髋屈肌群 · 肩带和躯干稳定",
    tips: [
      "起始：伸臂高位平板，双手大致在肩下，双脚脚尖撑地，骨盆相对稳定。",
      "交替：一侧膝向同侧胸前移到本版参考范围，受控伸回支撑位，再换另一侧。",
      "完成：左右各完整提膝并还原一次构成一个交替周期，过程中保持肩带和骨盆稳定。",
    ],
    reference: "本版为同侧提膝，交叉提膝另列；同版参考使用一致的节奏和提膝范围。",
    view: "斜侧面拍清两腿以核对交替顺序，正侧面补看肩髋排列和屈膝幅度。",
    error: "提膝时髋部明显抬高、骨盆旋转或遗漏换侧",
    cue: "减慢速度，先稳住双手和骨盆，再缩小幅度交替提膝。",
  },
};
const exerciseLibrary = {...EX, ...referenceStandards};

const icons={};let selected='squat',libExercise='squat',current=null,activeRecord=null,stream=null,timer=null,replayTimer=null,replayIndex=0,replayPos=0,lastRoute='home';let mode='auto',plan=[{exercise:'squat',sets:2,target:8,view:'side'},{exercise:'pushup',sets:2,target:6,view:'side'}];let settings={text:true,voice:false,theme:'dark'};try{settings={...settings,...JSON.parse(localStorage.getItem('movesight-settings')||'{}')}}catch{};let saved=[];try{saved=JSON.parse(localStorage.getItem('movesight-web-v1')||'[]');if(!Array.isArray(saved))saved=[]}catch{};let planStore=[];try{planStore=JSON.parse(localStorage.getItem('movesight-plans-v1')||'[]');if(!Array.isArray(planStore))planStore=[]}catch{};let calMonth=new Date(),calSelected=new Date(),schedKind='once',schedDays=[1,3,5],schedEdit=null,schedPlan=[{exercise:'squat',sets:3,target:10,view:'side'}],reportFilter='all',libFilter='all',heroPlaying=true,heroPhase=0,correctionUntil=0,forcedQuality=null;const copyPlan=p=>p.map(x=>({...x}));const dateKey=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;const typeLabel=t=>({bodyweight:'徒手',dumbbell:'哑铃',barbell:'杠铃',machine:'器械',cable:'绳索'}[t]||'徒手');function persistPlans(){try{localStorage.setItem('movesight-plans-v1',JSON.stringify(planStore));return true}catch{return false}}function validPlan(p){return p.length>0&&p.every(x=>EX[x.exercise]&&Number.isInteger(+x.sets)&&+x.sets>=1&&+x.sets<=10&&Number.isInteger(+x.target)&&+x.target>=1&&+x.target<=50&&['side','front','oblique'].includes(x.view)&&(x.weight===undefined||Number.isFinite(+x.weight)&&+x.weight>=0&&+x.weight<=500))}function planDesc(p){return p.map(x=>EX[x.exercise].name+' '+x.sets+'×'+x.target+(x.weight>0?' @ '+x.weight+'kg':'')).join(' · ')}function refreshImport(){let el=$('planImport');if(!el)return;let old=el.value;el.innerHTML='<option value="">选择已保存计划</option>'+'<option value="sample-hour-plan">60 分钟综合力量（示例）</option>'+planStore.map(x=>`<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('');if(old==='sample-hour-plan'||planStore.some(x=>x.id===old))el.value=old}function loadPlan(id){let x=id==='sample-hour-plan'?{name:'60 分钟综合力量（示例）',plan:hourPlan,rest:120,mode:'auto'}:planStore.find(p=>p.id===id);if(!x)return;plan=copyPlan(x.plan);mode=x.mode||'auto';$('restSeconds').value=String(x.rest??60);$('view').value=plan[0].view;route('prepare');toast('已导入 '+x.name)}function savePlanFromPrepare(){let name=$('savePlanName').value.trim();if(!name){toast('请填写计划名称');return}if(!validPlan(plan)){toast('请检查组数和次数');return}planStore.push({id:'plan-'+Date.now(),name,kind:'template',plan:copyPlan(plan),rest:+$('restSeconds').value,mode});let ok=persistPlans();refreshImport();$('savePlanName').value='';toast(ok?'已保存到我的计划':'已保存到本页；浏览器存储不可用')}function matchesDate(x,d){return x.kind==='once'?x.date===dateKey(d):x.kind==='weekly'&&x.days?.includes(d.getDay())&&(!x.date||dateKey(d)>=x.date)}function renderCalendar(){let y=calMonth.getFullYear(),m=calMonth.getMonth(),first=new Date(y,m,1),start=new Date(y,m,1-((first.getDay()+6)%7));$('calendarMonth').textContent=y+' 年 '+(m+1)+' 月';$('calendarGrid').innerHTML=['一','二','三','四','五','六','日'].map(x=>`<div class="cal-week">${x}</div>`).join('')+Array.from({length:42},(_,i)=>{let d=new Date(start.getFullYear(),start.getMonth(),start.getDate()+i),n=planStore.filter(x=>matchesDate(x,d)).length;return `<button class="cal-day ${d.getMonth()!==m?'outside':''} ${dateKey(d)===dateKey(calSelected)?'chosen':''} ${dateKey(d)===dateKey(new Date())?'today':''}" data-cal="${dateKey(d)}" aria-label="${dateKey(d)}${n?' '+n+'项训练':''}">${d.getDate()}${n?`<span class="cal-dot"></span><small>${n} 项</small>`:''}</button>`}).join('');$('scheduleDate').textContent=calSelected.toLocaleDateString('zh-CN',{month:'long',day:'numeric',weekday:'long'});function item(x,full=false){return `<div class="schedule-item"><div><b>${esc(x.name)}</b><p>${x.time&&x.kind!=='template'?esc(x.time)+' · ':''}${esc(planDesc(x.plan))}</p>${full?`<p>${x.kind==='weekly'?'每周 '+x.days.map(d=>['日','一','二','三','四','五','六'][d]).join('、'):x.kind==='once'?x.date:'可随时导入'}</p>`:''}</div><div class="schedule-actions"><button class="mini-action" data-loadplan="${esc(x.id)}">开始</button><button class="mini-action" data-editplan="${esc(x.id)}">编辑</button>${full?`<button class="mini-action" data-deleteplan="${esc(x.id)}">删除</button>`:''}</div></div>`}$('dayPlans').innerHTML=planStore.filter(x=>matchesDate(x,calSelected)).map(x=>item(x)).join('')||'<p class="muted" style="padding:16px 0">当天没有安排训练。</p>';$('savedPlans').innerHTML=planStore.map(x=>item(x,true)).join('')||'<p class="muted" style="padding:16px 0">还没有保存的计划。</p>';refreshImport()}function renderSched(){['once','weekly','template'].forEach(k=>$('kind'+k[0].toUpperCase()+k.slice(1)).classList.toggle('active',schedKind===k));$('scheduleDateField').hidden=schedKind==='template';$('weekdayWrap').hidden=schedKind!=='weekly';$('weekdayRow').innerHTML=[1,2,3,4,5,6,0].map(d=>`<button class="weekday-chip ${schedDays.includes(d)?'active':''}" data-weekday="${d}">周${['日','一','二','三','四','五','六'][d]}</button>`).join('');$('scheduleRows').innerHTML=schedPlan.map((x,i)=>`<div class="sched-row"><label>动作<select data-sched="exercise" data-i="${i}">${Object.entries(EX).map(([k,v])=>`<option value="${k}" ${x.exercise===k?'selected':''}>${v.name}</option>`).join('')}</select></label><label>组数<input type="number" min="1" max="10" data-sched="sets" data-i="${i}" value="${x.sets}"></label><label>次数<input type="number" min="1" max="50" data-sched="target" data-i="${i}" value="${x.target}"></label><label>机位<select data-sched="view" data-i="${i}">${[['side','侧面'],['front','正面'],['oblique','斜侧']].map(([k,v])=>`<option value="${k}" ${x.view===k?'selected':''}>${v}</option>`).join('')}</select></label><button data-schedremove="${i}" aria-label="删除动作" ${schedPlan.length===1?'disabled':''}>×</button>${EX[x.exercise].type!=='bodyweight'?`<label class="sched-weight">重量（kg，可选）<input type="number" min="0" max="500" step="0.5" data-sched="weight" data-i="${i}" value="${x.weight??0}"></label>`:''}</div>`).join('');$('editorTitle').textContent=schedEdit?'编辑训练计划':'新建训练计划'}function newSched(){schedEdit=null;schedKind='once';schedDays=[1,3,5];schedPlan=[{exercise:'squat',sets:3,target:10,view:'side'}];$('scheduleName').value='';$('scheduleInputDate').value=dateKey(calSelected);$('scheduleRest').value='60';$('scheduleMode').value='auto';$('scheduleTime').value='18:00';renderSched()}function editSched(id){let x=planStore.find(p=>p.id===id);if(!x)return;schedEdit=id;schedKind=x.kind;schedDays=[...(x.days||[1,3,5])];schedPlan=copyPlan(x.plan);$('scheduleName').value=x.name;$('scheduleInputDate').value=x.date||dateKey(calSelected);$('scheduleRest').value=String(x.rest??60);$('scheduleMode').value=x.mode||'auto';$('scheduleTime').value=x.time||'18:00';renderSched();$('editorTitle').scrollIntoView({behavior:'smooth',block:'center'})}function saveSched(){let name=$('scheduleName').value.trim(),date=$('scheduleInputDate').value;if(!name||!validPlan(schedPlan)||(schedKind!=='template'&&!date)||(schedKind==='weekly'&&!schedDays.length)){toast('请填写计划名称、日期和有效训练目标');return}let x={id:schedEdit||'plan-'+Date.now(),name,kind:schedKind,date,time:$('scheduleTime').value,days:[...schedDays],plan:copyPlan(schedPlan),rest:+$('scheduleRest').value,mode:$('scheduleMode').value};let i=planStore.findIndex(p=>p.id===x.id);if(i>=0)planStore[i]=x;else planStore.push(x);let ok=persistPlans();renderCalendar();newSched();toast(ok?'计划已保存':'已保存到本页；浏览器存储不可用')} const now=new Date();const dateStr=d=>`${d.getFullYear()}/${String(d.getMonth()+1).padStart(2,'0')}/${String(d.getDate()).padStart(2,'0')}`;const duration=s=>`${String(Math.floor(s/60)).padStart(2,'0')}:${String(Math.floor(s%60)).padStart(2,'0')}`;
const exampleIds = new Set([
  'pushup', 'press', 'lateralRaise', 'row', 'curl', 'hammerCurl', 'wristCurl',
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

  const cable = exercise === 'lowCableCurl';
  const hammer = exercise === 'hammerCurl';
  return {
    ...standing, station:cable ? 'lowPulley' : null,
    load:cable ? 'cableBar' : hammer ? 'hammerEnd' : 'sideDumbbell',
    arms:[armAt(shoulder,84,84,82,-55,{...forearmStrength,hand:6})],
  };
}

function renderExerciseExample(exercise, phase, compact) {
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

function poseSVG(ex,phase=0,compact=false){
  if (exampleIds.has(ex)) return renderExerciseExample(ex, phase, compact);
let f=Math.max(0,Math.min(1,Number(phase)||0)),mix=(a,b)=>a.map((v,i)=>v+(b[i]-v)*f),p;const standing=[[140,28],[140,57],[140,105],[150,145],[150,183],[160,91],[165,115]],squat=[[155,43],[150,67],[111,116],[162,139],[150,183],[190,78],[222,83]];let a=standing,b=squat;if(ex==='bridge'){a=[[40,165],[67,159],[132,171],[178,119],[210,181],[80,174],[112,181]];b=[[40,165],[67,159],[132,125],[178,119],[210,181],[80,174],[112,181]]}else if(ex==='deadbug'){a=[[40,163],[67,162],[132,171],[156,117],[203,120],[85,112],[86,69]];b=[[40,163],[67,162],[132,171],[178,159],[235,163],[50,119],[15,94]]}p=a.map((v,i)=>mix(v,b[i]));let [h,sh,hip,k,ank,el,hand]=p;let light=document.documentElement.dataset.theme==='light',c=compact||light?'#59635c':'#abb5a8',stroke=compact||light?'#648700':'#BCF831',line=(u,v,w,col)=>`<path d="M${u.join(' ')} L${v.join(' ')}" stroke="${col}" stroke-width="${w}" stroke-linecap="round"/>`,joint=q=>`<circle cx="${q[0]}" cy="${q[1]}" r="3.5" fill="${stroke}"/>`;let equipment=EX[ex].type==='dumbbell'?`<path d="M${hand[0]-13} ${hand[1]}h26" stroke="#A69DF9" stroke-width="5"/><rect x="${hand[0]-16}" y="${hand[1]-8}" width="6" height="16" rx="2" fill="#A69DF9"/><rect x="${hand[0]+10}" y="${hand[1]-8}" width="6" height="16" rx="2" fill="#A69DF9"/>`:'';return `<svg viewBox="0 0 280 215" role="img" aria-label="${EX[ex].name}动作示意"><path d="M17 194H263" stroke="${stroke}" opacity=".45" stroke-width="1.4"/>${line(sh,hip,20,c)}${line(hip,k,14,c)}${line(k,ank,11,c)}${line(sh,el,11,c)}${line(el,hand,8,c)}<circle cx="${h[0]}" cy="${h[1]}" r="13" fill="${c}"/>${line(sh,hip,2,stroke)}${line(hip,k,2,stroke)}${line(k,ank,2,stroke)}${line(sh,el,2,stroke)}${line(el,hand,2,stroke)}${[sh,hip,k,ank,el,hand].map(joint).join('')}${line(ank,[ank[0]+15,ank[1]+3],7,c)}${equipment}</svg>`} function exerciseCards(target,library=false){if(library){renderLibraryCards();return}$(target).innerHTML=['squat','pushup'].map((id,i)=>{let x=EX[id];return `<button class="exercise exercise-${id}" data-exercise="${id}"><div class="ex-info"><div class="ex-number">0${i+1}</div><h3>${x.name}</h3><p>${x.desc}</p><span class="text-link">开始练习 <span class="ex-arrow">↗</span></span></div><div class="ex-art ${i?'dark':''}" role="img" aria-label="${x.name}运动主题创意素材"></div></button>`}).join('')}function libraryLabel(id, exercise) {
  const type = typeLabel(exercise.type);
  if (exercise.reference) return `${exercise.category} · ${type} · 参考标准`;
  return `${type} · ${['squat', 'pushup'].includes(id) ? '首期识别目标' : '动作演示'}`;
}

function renderLibraryCards() {
  const query = ($('librarySearch')?.value || '').trim().toLowerCase();
  const cards = Object.entries(exerciseLibrary)
    .filter(([, exercise]) => libFilter === 'all' || exercise.type === libFilter)
    .filter(([, exercise]) =>
      [exercise.name, exercise.desc, exercise.en, exercise.category, typeLabel(exercise.type)]
        .join(' ').toLowerCase().includes(query))
    .map(([id, exercise]) => `<button class="library-tile ${Object.hasOwn(EX, id) ? '' : 'library-tile-standard'} ${id === libExercise ? 'selected' : ''}" data-lib="${id}">
      <div><div class="lib-type">${esc(libraryLabel(id, exercise))}</div>
      <h3>${esc(exercise.name)}</h3><p>${esc(exercise.desc)}</p></div>
      ${Object.hasOwn(EX, id) ? poseSVG(id, .75, true) : ''}
    </button>`);
  $('libraryExercises').innerHTML = cards.join('') || '<p class="muted">没有符合条件的动作。</p>';
}
 function toast(t){$('toast').textContent=t;$('toast').classList.add('show');clearTimeout(toast.t);toast.t=setTimeout(()=>$('toast').classList.remove('show'),3000)};const CHECKS={squat:[{id:'squat_depth',name:'下蹲幅度不足',cue:'在舒适可控范围内增加下蹲幅度；不要强行追求深度。',basis:'侧面髋、膝、踝关键点与最低点阶段；与个人目标幅度比较。',views:['side','oblique']},{id:'squat_knee',name:'膝部轨迹偏离',cue:'保持足底稳定，让膝盖沿脚尖方向移动。',basis:'正面膝部与足部相对轨迹；仅正面且双腿可见时判断。',views:['front']},{id:'squat_tempo',name:'下降节奏过快',cue:'减慢下降阶段，控制下蹲后平稳起身。',basis:'动作下降阶段时长与计划节奏比较。',views:['side','front','oblique']}],pushup:[{id:'pushup_alignment',name:'髋部下沉',cue:'收紧核心与臀部，保持肩、髋、踝相对直线；必要时降低难度。',basis:'侧面肩、髋、踝排列与连续帧偏移。',views:['side','oblique']},{id:'pushup_depth',name:'屈肘幅度不足',cue:'在肩肘舒适范围内缓慢降低身体，再稳定推起。',basis:'侧面肘部角度与最低点动作阶段。',views:['side','oblique']},{id:'pushup_tempo',name:'下降节奏过快',cue:'控制下降，不依靠快速反弹完成下一次。',basis:'下降阶段时长与目标节奏比较。',views:['side','front','oblique']}]};function checks(ex){return CHECKS[ex]||[{id:ex+'_basic',name:EX[ex].error,cue:EX[ex].cue,basis:'该动作的教学提示；尚无已验证的识别规则。',views:['side','front','oblique']}]}function ruleFor(ex,id,reason){return checks(ex).find(x=>x.id===id||x.name===reason)||{id:ex+'_legacy',name:reason||EX[ex].error,cue:EX[ex].cue,basis:'旧版模拟记录未保存具体检查项。',views:[]}}function attachRule(rep,rule){rep.error_id=rule.id;rep.reason=rule.name;return rep}function ruleOf(rep,ex){return ruleFor(rep.exercise||ex,rep.error_id,rep.reason)}function simRule(ex,i,view='side'){let a=checks(ex).filter(x=>x.views.includes(view));return (a.length?a:checks(ex))[Math.floor(i/4)%(a.length||checks(ex).length)]}let forcedRule=null,lastAdviceRule=null;function adviceHTML(r){return `<div class="advice-item"><b>${esc(r.name)}</b><p>${esc(r.cue)}</p><small>观测依据：${esc(r.basis)}</small></div>`}function reportAdvice(rows,ex){let m=new Map();rows.filter(r=>r.quality==='fail').forEach(r=>{let q=ruleOf(r,ex),k=(r.exercise||ex)+'/'+q.id;if(!m.has(k))m.set(k,{q,ex:r.exercise||ex,n:0,first:r.globalIndex});m.get(k).n++});return `<section class="error-summary"><h2>训练建议</h2><p class="advice-source">基于本次已记录错误；模拟数据不代表实际动作诊断。</p>${[...m.values()].sort((a,b)=>b.n-a.n).map(x=>`<div class="advice-item"><div><b>${esc(EX[x.ex].name)} · ${esc(x.q.name)}</b><span class="advice-count">${x.n} 次</span><p>${esc(x.q.cue)}</p><small>观测依据：${esc(x.q.basis)}</small></div><button class="text-link" data-replay="${x.first}">查看对应动作 →</button></div>`).join('')||'<p class="muted">没有已确认的错误。无法判断的动作不生成纠错建议。</p>'}</section>`}function makeRep(i,ex,base=0,view="side"){let q=i%7===0?'unknown':i%4===0?'fail':'pass';let rep={exercise:ex,rep_id:'rep-'+i,attempt_index:i,completed_index:i,state:'completed',start_ms:base,end_ms:base+2500,quality:q,reason:q==='unknown'?'观测不足':'本检查范围通过'};return q==='fail'?attachRule(rep,simRule(ex,i,view)):rep};const samples=[{id:'sample-1',exercise:'squat',date:'2026/11/14',source:'sample',seconds:42,reps:Array.from({length:12},(_,i)=>makeRep(i+1,'squat',i*3500))},{id:'sample-2',exercise:'pushup',date:'2026/11/12',source:'sample',seconds:29,reps:Array.from({length:8},(_,i)=>makeRep(i+1,'pushup',i*3500))}];const hourPlan=[{exercise:'squat',sets:3,target:12,view:'side'},{exercise:'pushup',sets:3,target:10,view:'side'},{exercise:'lunge',sets:3,target:10,view:'front'},{exercise:'curl',sets:3,target:12,view:'side'},{exercise:'row',sets:3,target:10,view:'oblique'},{exercise:'deadlift',sets:3,target:8,view:'side'}];hourPlan[3].weight=6;hourPlan[4].weight=10;hourPlan[5].weight=30;const hourReps=[];let hourActive=0;hourPlan.forEach((p,pi)=>{for(let set=1;set<=p.sets;set++){let base=pi*600000+60000+(set-1)*180000;for(let j=0;j<p.target;j++){let r=makeRep(hourReps.length+1,p.exercise,base+j*5000,p.view);r.end_ms=r.start_ms+4000;r.set_id='set-'+pi+'-'+set;hourReps.push(r);hourActive+=4}}});samples.unshift({id:'sample-hour',exercise:'squat',date:dateStr(new Date()),source:'sample',seconds:3600,activeSeconds:hourActive,plan:hourPlan,reps:hourReps,completedSets:18,completion:'completed',restSeconds:120});function allRecords(){return [...saved,...samples]};function stats(rec){let a=rec.reps||[];let p=a.filter(r=>r.quality==='pass').length,f=a.filter(r=>r.quality==='fail').length,u=a.filter(r=>r.quality==='unknown').length;return {n:a.length,p,f,u,rate:p+f?Math.round(p/(p+f)*100):null}};function save(){try{localStorage.setItem('movesight-web-v1',JSON.stringify(saved));return true}catch{return false}};function updateHome(){let today=new Date();let todays=planStore.filter(x=>matchesDate(x,today));$('todayPlanEntry').hidden=!todays.length;$('todayPlanEntry').innerHTML=todays.length?`<div><h3>今日训练计划</h3><p>${esc(todays[0].name)} · ${esc(planDesc(todays[0].plan))}</p></div><button class="btn primary" data-loadplan="${esc(todays[0].id)}">导入训练 ↗</button>`:'';$('todayDate').textContent=today.toLocaleDateString('zh-CN',{month:'long',day:'numeric',weekday:'long'});let monday=new Date(today.getFullYear(),today.getMonth(),today.getDate()-((today.getDay()+6)%7)),end=new Date(monday.getFullYear(),monday.getMonth(),monday.getDate()+7);let all=allRecords().filter(r=>{let d=new Date(r.date.replace(/\//g,'-')+'T00:00:00');return d>=monday&&d<end}),reps=all.reduce((n,r)=>n+stats(r).n,0),p=all.reduce((n,r)=>n+stats(r).p,0),f=all.reduce((n,r)=>n+stats(r).f,0);$('homeSessions').textContent=all.length;$('homeReps').textContent=reps;$('homeRate').textContent=p+f?Math.round(p/(p+f)*100)+'%':'—';let days=['一','二','三','四','五','六','日'],counts=Array(7).fill(0);all.forEach(r=>{let d=new Date(r.date.replace(/\//g,'-')+'T00:00:00');counts[(d.getDay()+6)%7]+=stats(r).n});let max=Math.max(1,...counts);$('weekBars').innerHTML=days.map((d,i)=>`<div class="day-bar ${i===((today.getDay()+6)%7)?'current':''}" title="周${d} · ${counts[i]} 次"><small>周${d}</small><div class="bar-track ${counts[i]?'has-activity':''}"><span>${counts[i]||'·'}</span></div></div>`).join('')};function planName(r){return r.plan?.length>1?[...new Set(r.plan.map(p=>EX[p.exercise].name))].join(' + '):EX[r.exercise].name}function setMode(m){mode=m;renderChoices();updateInputHint()}function renderChoices(){ $('modeAuto').classList.toggle('selected',mode==='auto');$('modeManual').classList.toggle('selected',mode==='manual');$('modeAuto').setAttribute('aria-pressed',String(mode==='auto'));$('modeManual').setAttribute('aria-pressed',String(mode==='manual'));$('modeDesc').textContent=mode==='auto'?'按计划自动推进，动作不确定时等待确认。':'完成每组后，由你决定何时继续。';$('planModeLabel').textContent=mode==='auto'?'自动推进':'手动推进';$('addExercise').hidden=plan.length>=12;$('planRows').innerHTML=plan.map((p,i)=>`<div class="plan-row"><span class="seq">${String(i+1).padStart(2,'0')}</span><div class="plan-main"><label>动作<select data-plan="exercise" data-i="${i}">${Object.entries(EX).map(([k,e])=>`<option value="${k}" ${p.exercise===k?'selected':''}>${e.name}${['squat','pushup'].includes(k)?'':' · 演示'}</option>`).join('')}</select></label><div class="plan-fields"><label>组数<div class="stepper"><button type="button" data-step="-1" data-key="sets" data-i="${i}" aria-label="减少组数">−</button><input type="number" min="1" max="10" data-plan="sets" data-i="${i}" value="${p.sets}" aria-label="组数"><button type="button" data-step="1" data-key="sets" data-i="${i}" aria-label="增加组数">+</button></div></label><label>每组次数<div class="stepper"><button type="button" data-step="-1" data-key="target" data-i="${i}" aria-label="减少次数">−</button><input type="number" min="1" max="50" data-plan="target" data-i="${i}" value="${p.target}" aria-label="每组次数"><button type="button" data-step="1" data-key="target" data-i="${i}" aria-label="增加次数">+</button></div></label><label>机位<select data-plan="view" data-i="${i}">${[['side','侧面'],['front','正面'],['oblique','斜侧']].map(([v,n])=>`<option value="${v}" ${p.view===v?'selected':''}>${n}</option>`).join('')}</select></label></div>${EX[p.exercise].type!=='bodyweight'?`<label class="plan-weight">重量（kg，可选）<input type="number" min="0" max="500" step="0.5" data-plan="weight" data-i="${i}" value="${p.weight??0}" aria-label="重量公斤"></label>`:''}</div><div class="plan-actions"><button type="button" data-move="-1" data-i="${i}" aria-label="上移第 ${i+1} 项" ${i===0?'disabled':''}>↑</button><button type="button" data-move="1" data-i="${i}" aria-label="下移第 ${i+1} 项" ${i===plan.length-1?'disabled':''}>↓</button><button type="button" data-remove="${i}" aria-label="删除第 ${i+1} 项" ${plan.length===1?'disabled':''}>×</button></div></div>`).join('');$('prepText').checked=settings.text;$('prepVoice').checked=settings.voice;updatePlanTotal();updateViewAdvice()}function updatePlanTotal(){let n=plan.reduce((a,p)=>a+(Number(p.sets)||0)*(Number(p.target)||0),0);$('planTotal').textContent=plan.length+' 项 · '+n+' 次目标'}function updateViewAdvice(){let v=$('view').value;$('viewAdvice').textContent=v==='front'?'正面适合观察左右对称；深度等检查可能无法判断。':v==='oblique'?'斜侧面可观察部分身体排列；具体检查能力待验证。':'侧面优先观察动作幅度与身体排列。'}function applyTheme(){document.documentElement.dataset.theme=settings.theme==='light'?'light':'dark';$('themeToggle').textContent=settings.theme==='light'?'☾':'☀';$('themeToggle').setAttribute('aria-label',settings.theme==='light'?'切换深色主题':'切换浅色主题');document.querySelector('meta[name=theme-color]').content=settings.theme==='light'?'#FFFFFF':'#050505'}function saveSettings(){try{localStorage.setItem('movesight-settings',JSON.stringify(settings))}catch{}};
let cameraRequest=0,viewMode='demo',demoSpeed=1,demoPlaying=true,demoPhase=0,demoLast=0;
function syncCamera(){let on=!!stream;for(let id of ['cameraVideo','trainVideo']){let v=$(id);v.srcObject=stream||null;v.hidden=!on;if(on)v.play().catch(()=>{})}$('camPlaceholder').hidden=on;$('selfPlaceholder').hidden=on;$('cameraBtn').textContent=on?'关闭摄像头预览':'开启摄像头预览';$('camStatus').textContent=on?'已连接':'未连接';$('camStatus').className=on?'tag good':'tag';$('trainCamera').textContent=on?'关闭摄像头':'开启摄像头';$('trainVideo').style.transform=$('mirrorView').checked?'scaleX(-1)':'none'}
function stopCamera(){cameraRequest++;if(stream){stream.getTracks().forEach(t=>t.stop());stream=null}syncCamera()}
async function camera(device='',replace=false){if(stream&&!replace){stopCamera();return}if(!navigator.mediaDevices?.getUserMedia){toast('摄像头需要 HTTPS 或本机 localhost。');return}let token=++cameraRequest;try{let next=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:1280},height:{ideal:720},...(device?{deviceId:{exact:device}}:{})},audio:false});if(token!==cameraRequest||!['prepare','training'].includes(lastRoute)){next.getTracks().forEach(t=>t.stop());return}if(stream)stream.getTracks().forEach(t=>t.stop());stream=next;next.getVideoTracks().forEach(t=>t.addEventListener('ended',()=>{if(stream===next)stopCamera()}));syncCamera();if(lastRoute==='prepare'){$('sessionInput').value='self';updateInputHint()}else if(viewMode==='demo')setView('camera');try{let ds=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='videoinput'),sel=$('trainDevice');sel.replaceChildren(new Option('默认摄像头',''));ds.forEach((d,i)=>sel.add(new Option(d.label||'摄像头 '+(i+1),d.deviceId)));sel.value=next.getVideoTracks()[0]?.getSettings().deviceId||'';if(sel.selectedIndex<0)sel.selectedIndex=0}catch{}}catch(e){if(token===cameraRequest)toast('无法开启摄像头，请检查权限、设备连接或占用。')}}
function updateInputHint(){let self=$('sessionInput').value==='self';$('modeDesc').textContent=self?'手动记录次数；自动方式按组目标推进，不进行动作识别。':mode==='auto'?'按计划自动推进，动作不确定时等待确认。':'完成每组后，由你决定何时继续。'}
function setView(v){if(current&&v!==viewMode){current.cycleTick=0;current.phase=0;forcedQuality=null;forcedRule=null}viewMode=v;$('trainingStage').dataset.view=v;$('selfView').hidden=v==='demo';$('demoView').hidden=v==='camera';$('cameraOptions').hidden=v==='demo';$('demoOptions').hidden=v==='camera';document.querySelectorAll('[data-view-mode]').forEach(b=>{let on=b.dataset.viewMode===v;b.classList.toggle('active',on);b.setAttribute('aria-pressed',String(on))});if(current)renderTraining()}
function demoFrame(t){if(lastRoute==='training'&&current&&viewMode!=='camera'&&demoPlaying){if(demoLast)demoPhase=(demoPhase+Math.min(t-demoLast,100)*demoSpeed/4000)%1;let f=demoPhase<.5?demoPhase*2:2-demoPhase*2;if(t-(demoFrame.last||0)>45){$('trainingFigure').innerHTML=poseSVG(current.exercise,f);demoFrame.last=t}}demoLast=t;requestAnimationFrame(demoFrame)}requestAnimationFrame(demoFrame);
let reportScroll=0;function route(r,opts={}){let from=lastRoute;if(from==='analysis'&&r==='replay')reportScroll=window.scrollY;if(!['home','prepare','training','analysis','replay','history','library','settings'].includes(r))r='home';if(r==='training'&&!current)r='prepare';if(lastRoute==='training'&&r!=='training'&&current&&current.state!=='finished'){current.paused=true;current.cycleTick=0;current.phase=0;toast('训练已暂停，返回训练继续。')}if(['prepare','training'].includes(lastRoute)&&!['prepare','training'].includes(r))stopCamera();if(lastRoute==='replay'&&r!=='replay')stopReplay();document.querySelectorAll('.page').forEach(e=>e.classList.toggle('active',e.id==='page-'+r));document.querySelectorAll('.nav button').forEach(b=>b.classList.toggle('active',b.dataset.route===(r==='training'?'prepare':r==='replay'?'analysis':r)));lastRoute=r;if(location.hash!=='#'+r)history.replaceState(null,'','#'+r);if(r==='home')updateHome();if(r==='prepare'){renderChoices();refreshImport()}if(r==='settings'){renderCalendar();renderSched()}if(r==='training')renderTraining();if(r==='history')renderHistory();if(r==='analysis')renderAnalysis();if(r==='replay')renderReplay();if(r==='library'){renderLibrary();renderLibraryCards()}if(from==='replay'&&r==='analysis'){window.scrollTo({top:reportScroll,behavior:'instant'})}else if(from!==r&&opts.scroll!==false)window.scrollTo({top:0,behavior:'instant'})};function start(){if(!validPlan(plan)||plan.some(p=>!Number.isInteger(+p.sets)||+p.sets<1||+p.sets>10||!Number.isInteger(+p.target)||+p.target<1||+p.target>50)){toast('请输入有效的组数（1–10）和次数（1–50）。');return}if(current){route('training');return}forcedQuality=null;correctionUntil=0;$('correctionAlert').hidden=true;settings.text=$('prepText').checked;settings.voice=$('prepVoice').checked;saveSettings();let ps=plan.map(p=>({...p,sets:+p.sets,target:+p.target,view:p.view||'side'}));let first=ps[0];current={id:'demo-'+Date.now(),exercise:first.exercise,sets:first.sets,target:first.target,set:1,setCount:0,reps:[],elapsed:0,paused:false,phase:0,view:first.view,source:$('sessionInput').value==='self'?'self':'demo',groupOutcomes:{},sessionStart:performance.now(),date:dateStr(new Date()),plan:ps,planIndex:0,mode,restSeconds:+$('restSeconds').value,restLeft:0,state:first.view!==$('view').value?'viewcheck':mode==='auto'&&$('sessionInput').value!=='self'?'matching':'active',matchLeft:3,cycleTick:0,activeSeconds:0,restElapsed:0,pausedElapsed:0,completedSets:0};demoPhase=0;demoPlaying=true;route('training');setView(stream?'both':current.source==='self'?'camera':'demo');clearInterval(timer);timer=setInterval(tick,1000)};function nextStep(){let c=current;if(!c)return;c.lastManualEnd=Math.max(c.lastManualEnd||0,Math.round(performance.now()-c.sessionStart));demoPhase=0;$('trainingFigure').innerHTML=poseSVG(c.exercise,0);forcedQuality=null;correctionUntil=0;$('correctionAlert').hidden=true;if(c.set<c.sets){c.set++;c.setCount=0;c.cycleTick=0;c.phase=0;c.state=c.mode==='auto'&&c.source!=='self'?'matching':'active';c.matchLeft=3;c.paused=false;}else if(c.planIndex<c.plan.length-1){c.planIndex++;let p=c.plan[c.planIndex],oldView=c.view;c.exercise=p.exercise;c.sets=p.sets;c.target=p.target;c.view=p.view;c.set=1;c.setCount=0;c.cycleTick=0;c.phase=0;c.state=oldView!==p.view?'viewcheck':c.mode==='auto'&&c.source!=='self'?'matching':'active';c.matchLeft=3;c.paused=false;}else{c.state='finished';c.paused=false}renderTraining()}function setComplete(){let c=current;c.groupOutcomes['set-'+c.planIndex+'-'+c.set]='completed';c.completedSets++;c.phase=0;let last=c.set===c.sets&&c.planIndex===c.plan.length-1;if(last){c.state='finished';return}if(c.mode==='auto'){c.state='rest';c.restLeft=c.restSeconds;if(!c.restLeft)nextStep()}else c.state='between'}function tick(){let c=current;if(!c||c.state==='finished'||$('adviceDialog').open)return;c.elapsed++;if(c.paused){c.pausedElapsed++;renderTraining();return}if(c.state==='matching'){c.matchLeft--;if(c.matchLeft<=0){c.state='active';c.cycleTick=0}renderTraining();return}if(c.state==='uncertain'||c.state==='between'||c.state==='viewcheck'){renderTraining();return}if(c.state==='rest'){c.restElapsed++;c.restLeft--;if(c.restLeft<=0)nextStep();renderTraining();return}if(c.state!=='active')return;c.activeSeconds++;if(c.source==='self'||viewMode==='camera'){renderTraining();return}c.cycleTick++;c.phase=c.cycleTick%4<2?0:1;if(c.cycleTick%4===0&&c.setCount<c.target){c.setCount++;let n=c.reps.length+1,rep=makeRep(n,c.exercise,Math.max(0,(c.elapsed-4)*1000),c.view);rep.end_ms=c.elapsed*1000;rep.set_id='set-'+c.planIndex+'-'+c.set;if(forcedQuality){rep.quality=forcedQuality;rep.reason=forcedQuality==='unknown'?'观测不足':'本检查范围通过';delete rep.error_id;if(forcedQuality==='fail')attachRule(rep,forcedRule||simRule(c.exercise,n,c.view));forcedQuality=null;forcedRule=null}c.reps.push(rep);if(rep.quality==='fail'){showCorrection(rep.exercise,ruleOf(rep,c.exercise))}if(settings.voice&&rep.quality==='fail'&&'speechSynthesis'in window){let u=new SpeechSynthesisUtterance(ruleOf(rep,c.exercise).cue);u.lang='zh-CN';speechSynthesis.speak(u)}if(c.setCount>=c.target)setComplete()}renderTraining()};function showCorrection(ex,rule=checks(ex)[0]){lastAdviceRule=rule;$('correctionTitle').textContent=rule.name;$('correctionText').textContent=rule.cue;correctionUntil=Date.now()+6500;$('correctionAlert').hidden=!settings.text;}function renderTraining(){let c=current;if(!c)return;if(Date.now()>correctionUntil||!['active','rest','between'].includes(c.state)||c.paused)$('correctionAlert').hidden=true;let states={viewcheck:'调整机位',matching:'正在匹配动作',active:'训练中',uncertain:'等待确认',rest:'组间休息',between:'本组完成',finished:'计划已完成'};let stage=c.paused?'已暂停':states[c.state];$('trainTitle').textContent=EX[c.exercise].name+'训练';$('trainClock').textContent=duration(c.elapsed);$('trainModeTag').textContent=c.source==='self'?'自主训练 · 手动记录':(c.mode==='auto'?'自动匹配':'手动选择')+' · 模拟';$('setLabel').textContent=`第 ${c.set} 组 / ${c.sets} 组`;$('repCount').textContent=c.setCount;$('targetCount').textContent='/ '+c.target;$('phaseLabel').textContent=c.paused?'暂停':c.state==='active'?(c.source==='self'?'自行控制节奏':viewMode==='camera'?'模拟计数暂停':(c.phase?'下降 / 屈曲':'上升 / 伸展')):stage;$('phaseDetail').textContent=$('phaseLabel').textContent;$('progressFill').style.width=100*c.setCount/c.target+'%';$('totalRep').textContent=c.reps.length;if(!$('trainingFigure').firstChild)$('trainingFigure').innerHTML=poseSVG(c.exercise,0);let last=c.reps.filter(x=>x.set_id==='set-'+c.planIndex+'-'+c.set).at(-1);$('qualityDetail').textContent=c.source==='self'?'未检测':last?qualityLabel(last.quality):'待完成';let next=c.set<c.sets?EX[c.exercise].name+' · 第 '+(c.set+1)+' 组':c.plan[c.planIndex+1]?EX[c.plan[c.planIndex+1].exercise].name:'训练报告';let totalGoal=c.plan.reduce((n,p)=>n+p.sets*p.target,0);$('sessionProgress').textContent=`${c.reps.length} / ${totalGoal} 次 · ${c.completedSets} / ${c.plan.reduce((n,p)=>n+p.sets,0)} 组`;$('sessionProgressFill').style.width=100*c.reps.length/totalGoal+'%';$('sessionNext').textContent=next;$('manualTakeover').hidden=c.mode!=='auto'||c.state==='finished';$('feedbackTitle').textContent=c.paused?'已暂停':c.state==='viewcheck'?'调整拍摄机位':c.state==='matching'?'匹配 '+EX[c.exercise].name:c.state==='uncertain'?'需要确认动作':c.state==='rest'?'休息 '+c.restLeft+' 秒':c.state==='finished'?'训练完成':c.state==='between'?'本组完成':c.source==='self'?'自主训练':viewMode==='camera'?'摄像头预览':last?.quality==='fail'?ruleOf(last,c.exercise).name:last?.quality==='unknown'?'无法判断':'保持节奏';$('feedbackText').textContent=c.paused?'继续后开始新的动作周期。':c.state==='viewcheck'?'请调整至'+({side:'侧面',front:'正面',oblique:'斜侧面'}[c.view])+'并确认。':c.state==='matching'?'模拟候选将在 '+Math.max(0,c.matchLeft)+' 秒内稳定；尚未计数。':c.state==='uncertain'?'候选与计划不一致。当前不计数，请确认计划动作或手动继续。':c.state==='rest'?'接下来：'+next:c.state==='finished'?'已达到本次计划，查看报告和逐次记录。':c.state==='between'?'准备好后进入下一组。':last?.quality==='fail'?ruleOf(last,c.exercise).cue:c.source==='self'?'按自己的节奏训练；完成一次后手动记录。':viewMode==='camera'?'切换到示范或双画面继续模拟计数。':last?.quality==='unknown'?'当前观测不足，不形成质量结论。':'按自己的节奏完成动作。';document.querySelector('.feedback-box').hidden=!settings.text&&c.state==='active';$('liveState').textContent=stage;$('pauseBtn').textContent=c.paused?'继续':'暂停';$('pauseBtn').disabled=['finished','uncertain','between','viewcheck'].includes(c.state);$('nextSet').textContent=c.state==='rest'?'跳过休息':c.state==='between'?(c.set<c.sets?'下一组':'下一项'):'下一组';$('nextSet').disabled=c.state==='finished';$('nextExercise').disabled=c.state==='finished'||c.planIndex>=c.plan.length-1;$('selfCounter').hidden=c.source!=='self';$('manualRep').disabled=c.state!=='active'||c.paused;document.querySelector('#page-training .stage-caption').hidden=true;$('stageSource').textContent=c.source==='self'?'手动计数 · 不检测动作质量':viewMode==='camera'?'摄像头预览 · 模拟计数已暂停':'模拟计数 · 非真实检测';$('demoError').disabled=c.source==='self'||viewMode==='camera';$('demoUnknown').disabled=c.source==='self'||viewMode==='camera';$('liveRepStrip').innerHTML=c.reps.filter(x=>x.set_id==='set-'+c.planIndex+'-'+c.set).map(x=>`<span class="rep ${x.quality}">${x.completed_index}</span>`).join('');$('sessionJourney').innerHTML=c.plan.map((p,i)=>`<div class="journey-step ${i===c.planIndex?'active':i<c.planIndex?'done':''}"><span class="j-index">${i<c.planIndex?(Array.from({length:p.sets},(_,j)=>c.groupOutcomes['set-'+i+'-'+(j+1)]).every(x=>x==='completed')?'✓':'—'):String(i+1).padStart(2,'0')}</span><div><b>${EX[p.exercise].name}</b><small>${i===c.planIndex?'第 '+c.set+' / '+p.sets+' 组':p.sets+' 组 × '+p.target+' 次 · '+({side:'侧面',front:'正面',oblique:'斜侧'}[p.view]||'侧面')}</small></div></div>`).join('')+`<div class="journey-step ${c.state==='finished'?'active':''}"><span class="j-index">↗</span><div><b>训练复盘</b><small>${c.completedSets} / ${c.plan.reduce((n,p)=>n+p.sets,0)} 组</small></div></div>`;$('matchConsole').hidden=!['matching','uncertain','viewcheck'].includes(c.state);$('matchTitle').textContent=c.state==='viewcheck'?'机位切换':c.state==='uncertain'?'候选冲突':c.state==='matching'?'自动匹配':'自动训练';$('matchText').textContent=c.state==='viewcheck'?'下一项需要不同拍摄视角，确认后继续。':c.state==='uncertain'?'模拟候选：'+EX[c.exercise==='squat'?'pushup':'squat'].name+'，计划为 '+EX[c.exercise].name+'。':c.state==='matching'?'模拟匹配：'+EX[c.exercise].name:'按当前计划继续训练。';$('matchActions').innerHTML=c.state==='viewcheck'?'<button class="btn primary" id="confirmView">机位已调整</button>':c.state==='uncertain'?'<button class="btn primary" id="confirmMatch">确认计划动作</button><button class="btn outline" id="manualMatch">改为手动控制</button>':c.state==='matching'?'<button class="btn outline" id="simulateConflict">模拟识别冲突</button>':'';if(c.state==='finished'&&!c.finishedTimer){c.finishedTimer=true;setTimeout(()=>{if(current===c&&c.state==='finished')stop()},1800)}};
function stop(){if(!current)return;if(current.setCount>0)closeGroup(current);stopCamera();forcedQuality=null;$('correctionAlert').hidden=true;clearInterval(timer);if('speechSynthesis'in window)speechSynthesis.cancel();let rec={...current,seconds:Math.max(current.elapsed,Math.ceil((current.reps.at(-1)?.end_ms||0)/1000)),completion:current.state==='finished'&&current.completedSets===current.plan.reduce((n,p)=>n+p.sets,0)?'completed':'ended_early'};delete rec.paused;delete rec.phase;delete rec.setCount;delete rec.finishedTimer;saved.unshift(rec);let persisted=save();activeRecord=rec;reportFilter='all';current=null;route('analysis');toast(persisted?'训练记录已保存':'记录已生成；浏览器存储不可用')};function chooseRecord(id,go='analysis'){reportFilter='all';activeRecord=allRecords().find(x=>x.id===id)||allRecords()[0];route(go)};function qualityLabel(q){return {pass:'通过',fail:'未通过',unknown:'无法判断'}[q]||'待评估'};function renderAnalysis(){let rec=activeRecord||samples[0];activeRecord=rec;let whole=stats(rec), ps=rec.plan||[{exercise:rec.exercise,sets:1,target:rec.reps.length,view:'side'}];if(reportFilter!=='all'&&!ps[+reportFilter])reportFilter='all';let selected=reportFilter==='all'?null:+reportFilter,rows=rec.reps.map((r,i)=>({...r,globalIndex:i})).filter(r=>selected===null||r.set_id?.startsWith('set-'+selected+'-')||(!rec.plan&&selected===0)),s=stats({reps:rows});let label=selected===null?'整场训练':EX[ps[selected].exercise].name,score=s.rate===null?'—':s.rate+'%',cand=rows.filter(r=>r.quality==='fail').slice(0,5);$('analysisSubtitle').textContent=`${rec.date} · ${planName(rec)} · ${rec.source==='sample'?'示例数据':rec.source==='self'?'自主训练 · 手动记录':'模拟记录'}`;$('reportTabs').innerHTML='<button class="report-tab '+(selected===null?'active':'')+'" data-report="all">整场训练</button>'+ps.map((p,i)=>`<button class="report-tab ${selected===i?'active':''}" data-report="${i}">${String(i+1).padStart(2,'0')} ${EX[p.exercise].name}</button>`).join('');let planRows=ps.map((p,i)=>{let rs=rec.reps.filter(r=>r.set_id?.startsWith('set-'+i+'-')||(!rec.plan&&i===0)),st=stats({reps:rs});return `<div class="report-sched-row"><span>${String(i+1).padStart(2,'0')}</span><strong>${EX[p.exercise].name} <span class="muted" style="font-weight:400;font-size:11px">${typeLabel(EX[p.exercise].type)}${p.weight>0?' · '+p.weight+'kg':''}</span></strong><span>${rec.quality_count?rs.filter(r=>r.credited??r.quality==="pass").length:st.n}/${p.sets*p.target} ${rec.quality_count?"次已计入":"次"}</span><span>${st.rate===null?'—':st.rate+'%'}</span><span class="sched-time">${rs.length?duration(rs[0].start_ms/1000)+'–'+duration(rs.at(-1).end_ms/1000):'—'}</span><button data-report="${i}">分析 ↗</button></div>`}).join('');let groups=[];for(let i=0;i<ps.length;i++){if(selected!==null&&i!==selected)continue;for(let g=1;g<=ps[i].sets;g++){let rr=rows.filter(r=>r.set_id==='set-'+i+'-'+g||(!rec.plan&&i===0&&g===1));if(rr.length)groups.push(`<div class="report-group"><div class="report-group-head"><b>${EX[ps[i].exercise].name} · 第 ${g} 组</b><span>${rr.length} 次 · ${duration(rr[0].start_ms/1000)}–${duration(rr.at(-1).end_ms/1000)}</span></div><div class="event-strip review-strip">${rr.map(r=>`<button class="rep ${r.quality}" data-replay="${r.globalIndex}" aria-label="第${r.completed_index}次 ${rec.count_policy&&r.credited?"已计入":qualityLabel(r.quality)}"><span>${String(r.completed_index).padStart(2,'0')}</span><small>${rec.count_policy&&r.credited?"已计入":qualityLabel(r.quality)}</small></button>`).join('')}</div></div>`)}}$('analysisContent').innerHTML=`<div class="result-board"><div class="result-main"><div class="result-top"><span>${label} · ${rec.completion==='ended_early'?'提前结束':'训练总结'}</span><span class="tag demo">${rec.source==='sample'?'示例':rec.source==='self'?'手动':'模拟'}</span></div><div class="result-number">${rec.quality_count?rows.filter(r=>r.credited??r.quality==="pass").length:s.n}<span>次</span></div><div class="result-main-foot"><span>${rec.quality_count?"已计入 · "+s.n+" 次完整动作":"完成动作"}</span><span>${selected===null?'训练时长 '+duration(rec.seconds):ps[selected].sets+' 组 × '+ps[selected].target+' 次'}</span></div></div><div class="result-quality"><h2>动作质量</h2><div class="result-rate">${score}</div><p>已判定通过率</p><div class="quality-bar"><span style="width:${s.n?s.p/s.n*100:0}%"></span><span style="width:${s.n?s.f/s.n*100:0}%"></span><span style="width:${s.n?s.u/s.n*100:0}%"></span></div><div class="legend"><span>通过 ${s.p}</span><span>未通过 ${s.f}</span><span>未知 ${s.u}</span></div><p class="small-print">通过 ÷（通过 + 未通过）；未知不计入分母。</p></div></div>${selected===null?`<div class="report-summary-meta"><span>${ps.length} 项动作</span><span>${ps.reduce((n,p)=>n+p.sets,0)} 组计划</span><span>${rec.completedSets??'—'} 组完成</span>${rec.groupOutcomes?`<span>${Object.values(rec.groupOutcomes).filter(x=>x==='partial').length} 组部分完成 · ${Object.values(rec.groupOutcomes).filter(x=>x==='skipped').length} 组跳过</span><span>${Math.max(0,ps.reduce((n,p)=>n+p.sets,0)-Object.keys(rec.groupOutcomes).length)} 组未开始</span>`:''}<span>${rec.activeSeconds!==undefined?'动作时间 '+duration(rec.activeSeconds):''}</span></div><h2>训练内容</h2><div class="report-schedule">${planRows}</div>`:`<div class="report-summary-meta"><span>${typeLabel(EX[ps[selected].exercise].type)}</span><span>机位：${({side:'侧面',front:'正面',oblique:'斜侧'})[ps[selected].view]}</span>${ps[selected].weight>0?'<span>训练重量 '+ps[selected].weight+' kg</span>':''}</div>`}${reportAdvice(rows,rec.exercise)}<div class="rep-section"><div class="section-head"><div><h2>${label} · 逐次动作</h2><p>按组查看动作结果，点击单次动作复盘。</p></div></div><div class="${selected===null?'report-overview-groups':''}">${groups.join('')||'<p class="muted">没有完成动作</p>'}</div></div><div class="review-board"><div class="review-lead"><div class="eyebrow">复盘重点</div><h2>${cand.length?'重点错误':'本次回顾'}</h2><p>${cand.length?esc(ruleOf(cand[0],rec.exercise).cue):'没有已确认的失败片段。'}</p></div><div class="review-list">${cand.map(r=>`<div class="list-row"><div><b>第 ${r.completed_index} 次 · ${EX[r.exercise||rec.exercise].name} · ${esc(r.reason)}</b><p>${duration(r.start_ms/1000)}–${duration(r.end_ms/1000)}</p></div><button class="text-link" data-replay="${r.globalIndex}">回放 ↗</button></div>`).join('')||'<div class="empty">没有可推荐的失败动作。</div>'}</div></div><p class="small-print report-disclosure">${rec.source==='self'?'手动记录；未进行姿态检测或质量评价。':'模拟训练报告，非真实动作识别结果。'}</p>`} function renderHistory(){let ex=$('filterExercise').value,source=$('filterSource').value,q=$('searchHistory').value.trim();let rows=allRecords().filter(r=>(ex==='all'||r.exercise===ex||r.plan?.some(p=>p.exercise===ex))&&(source==='all'||r.source===source)&&(!q||`${r.date} ${planName(r)}`.includes(q)));$('historyRows').innerHTML=rows.length?rows.map(r=>{let s=stats(r);return `<tr><td>${esc(r.date)}</td><td><b>${planName(r)}</b></td><td>${s.n} 次</td><td>${s.rate===null?'—':s.rate+'%'}</td><td><span class="tag demo">${r.source==='sample'?'示例':r.source==='self'?'手动':'模拟'}</span></td><td><button class="text-link" data-record="${r.id}">查看报告 →</button></td></tr>`}).join(''):'<tr><td colspan="6" class="empty">没有符合条件的训练记录。</td></tr>'};function renderReplay(){let r=activeRecord||allRecords()[0];activeRecord=r;replayIndex=Math.max(0,Math.min(replayIndex,r.reps.length-1));let rep=r.reps[replayIndex];replayPos=rep?rep.start_ms:0;$('replaySubtitle').textContent=`${r.date} · ${planName(r)} · ${r.source==='sample'?'示例':r.source==='self'?'手动':'模拟'}动作区间`;$('replayCount').textContent=r.reps.length+' 次';let groups=[...new Set(r.reps.map(x=>x.set_id||'legacy'))];let group=rep?.set_id||'legacy';$('replayGroup').innerHTML=groups.map(g=>{let x=r.reps.find(y=>(y.set_id||'legacy')===g),m=g.match(/^set-(\d+)-(\d+)$/);return `<option value="${esc(g)}" ${g===group?'selected':''}>${EX[x.exercise||r.exercise].name}${m?' · 第 '+m[2]+' 组':''}</option>`}).join('');$('replayGroup').disabled=!groups.length;let key=g=>g==='legacy'?'legacy':g.split('-')[1],keys=[...new Set(groups.map(key))],cur=key(group);$('replayExercise').innerHTML=keys.map(k=>{let x=r.reps.find(y=>key(y.set_id||'legacy')===k);return `<option value="${esc(k)}" ${k===cur?'selected':''}>${k==='legacy'?'':String(+k+1).padStart(2,'0')+' · '}${esc(EX[x.exercise||r.exercise].name)}</option>`}).join('');$('replayExercise').disabled=!keys.length;$('replayGroupButtons').innerHTML=groups.filter(g=>key(g)===cur).map(g=>`<button class="${g===group?'active':''}" data-group="${esc(g)}">第 ${g==='legacy'?1:g.split('-')[2]} 组</button>`).join('');$('replaySlider').max=Math.max(1,r.seconds*1000,r.reps.at(-1)?.end_ms||0);$('replayDuration').textContent=duration(Number($('replaySlider').max)/1000);$('replayRepStrip').innerHTML=r.reps.map((x,i)=>(x.set_id||'legacy')===group?`<button class="rep ${x.quality} ${i===replayIndex?'selected':''}" data-replay="${i}">${i+1}</button>`:'').join('');$('replayDetail').innerHTML=rep?`<span class="tag ${rep.quality==='pass'?'good':rep.quality==='fail'?'bad':'unknown'}">${qualityLabel(rep.quality)}</span><h3>第 ${rep.completed_index} 次 · ${EX[rep.exercise||r.exercise].name} · ${esc(rep.reason)}</h3><p>${duration(rep.start_ms/1000)} — ${duration(rep.end_ms/1000)}</p><p style="margin-top:10px">${rep.quality==='fail'?esc(ruleOf(rep,r.exercise).cue):rep.quality==='unknown'?'观测不足，不能形成可靠结论。':'本检查范围内未发现对应错误。'}</p>${rep.quality==='fail'?'<p class="advice-source">观测依据：'+esc(ruleOf(rep,r.exercise).basis)+'</p>':''}`:'<h3>无动作片段</h3><p>本次训练没有已完成动作。</p>';$('prevRep').disabled=replayIndex<=0;$('nextRep').disabled=replayIndex>=r.reps.length-1;$('playReplay').disabled=!rep||r.source==='self';updateReplay()};function updateReplay(){let r=activeRecord||allRecords()[0];$('replaySlider').value=replayPos;$('replayTime').textContent=duration(replayPos/1000)+' / '+duration(Number($('replaySlider').max)/1000);let rep=r.reps[replayIndex],p=rep&&replayPos>=rep.start_ms&&replayPos<rep.end_ms&&((replayPos-rep.start_ms)%(rep.end_ms-rep.start_ms)>(rep.end_ms-rep.start_ms)/2)?1:0;$('replayFigure').innerHTML=r.source==='self'?'<div style="padding:32px;text-align:center;color:var(--muted)">手动记录，无实际录像或动作轨迹</div>':rep&&replayPos>=rep.start_ms&&replayPos<=rep.end_ms?poseSVG(rep.exercise||r.exercise,p):'<div style="padding:32px;text-align:center;color:#a0a3a0">此时间点没有动作片段</div>'};function stopReplay(){clearInterval(replayTimer);replayTimer=null;$('playReplay').textContent='播放示意'};
let libraryExampleFrame = 0;

function showLibraryExample(phase) {
  $('libraryExample').innerHTML = poseSVG(libExercise, phase);
}

function stopLibraryExample() {
  cancelAnimationFrame(libraryExampleFrame);
  libraryExampleFrame = 0;
  $('libraryExamplePlay').textContent = '播放动作示例';
}

function resetLibraryExample() {
  stopLibraryExample();
  showLibraryExample(0);
}
$('libraryExamplePlay').onclick = () => {
  if (libraryExampleFrame) {
    stopLibraryExample();
    return;
  }
  const started = performance.now();
  const duration = 4000;
  let painted = started;
  $('libraryExamplePlay').textContent = '停止播放';
  function draw(now) {
    const elapsed = now - started;
    if (lastRoute !== 'library') {
      stopLibraryExample();
      return;
    }
    if (elapsed >= duration) {
      showLibraryExample(0);
      stopLibraryExample();
      return;
    }
    if (now - painted >= 32) {
      showLibraryExample(1 - Math.abs(1 - 2 * elapsed / duration));
      painted = now;
    }
    libraryExampleFrame = requestAnimationFrame(draw);
  }
  showLibraryExample(0);
  libraryExampleFrame = requestAnimationFrame(draw);
};
function renderLibrary() {
  const exercise = exerciseLibrary[libExercise];
  const hasDemo = Object.hasOwn(EX, libExercise);
  const tips = exercise.reference
    ? [...exercise.tips, `参考一致性：${exercise.reference}`]
    : exercise.tips;

  $('libraryExample').hidden = !hasDemo;
  $('libraryExamplePlay').hidden = !hasDemo;
  $('libraryStart').hidden = !hasDemo;
  if (hasDemo) {
    resetLibraryExample();
  } else {
    stopLibraryExample();
    $('libraryExample').replaceChildren();
  }
  $('libraryTitle').textContent = `${exercise.name} · ${exercise.en}`;
  $('libraryType').textContent = libraryLabel(libExercise, exercise);
  $('libraryTips').innerHTML = tips.map(tip => `<li><span class="dot"></span>${esc(tip)}</li>`).join('');
  $('libraryView').textContent = exercise.view;
  $('libraryLogicIntro').textContent = '';
  const observations = exercise.reference ? [{name: exercise.error, cue: exercise.cue}] : checks(libExercise);
  $('libraryLogicList').innerHTML = observations.map(item =>
    `<li><b>${esc(item.name)}</b>${esc(item.cue)}</li>`).join('');
  $('libraryLogicNote').textContent = exercise.reference
    ? '拍摄观察点和练习提示供人工核对。'
    : '仅在相应机位与关键点可见时判断。';
}
document.addEventListener('click',e=>{let b=e.target.closest('button');if(!b)return;if(b.dataset.route){let r=b.dataset.route;if(r==='prepare'&&current)r='training';route(r)}if(b.dataset.exercise){selected=b.dataset.exercise;mode='manual';plan=[{exercise:selected,sets:3,target:10,view:'side'}];route('prepare')}if(b.dataset.select){selected=b.dataset.select;renderChoices()}if(b.dataset.lib){libExercise=b.dataset.lib;renderLibrary();$('exerciseDetail').scrollIntoView({behavior:'smooth',block:'start'})}if(b.dataset.record){chooseRecord(b.dataset.record)}if(b.dataset.replay!==undefined){stopReplay();replayIndex=Number(b.dataset.replay);if(lastRoute==='replay'){let y=window.scrollY;renderReplay();window.scrollTo({top:y,behavior:'instant'})}else{route('replay')}}if(b.dataset.setting){let k=b.dataset.setting;settings[k]=!settings[k];b.classList.toggle('on',settings[k]);b.setAttribute('aria-checked',String(settings[k]));try{localStorage.setItem('movesight-settings',JSON.stringify(settings))}catch{};toast('偏好已更新')}});$('themeToggle').onclick=()=>{settings.theme=settings.theme==='light'?'dark':'light';applyTheme();saveSettings();if(lastRoute==='replay')updateReplay();if(lastRoute==='training')renderTraining()};$('modeAuto').onclick=()=>setMode('auto');$('modeManual').onclick=()=>setMode('manual');$('addExercise').onclick=()=>{if(plan.length<12){plan.push({exercise:plan.at(-1).exercise==='squat'?'pushup':'squat',sets:2,target:6,view:'side'});renderChoices()}};$('planRows').addEventListener('input',e=>{let k=e.target.dataset.plan;if(k){let p=plan[+e.target.dataset.i];p[k]=['exercise','view'].includes(k)?e.target.value:e.target.valueAsNumber;if(k==='exercise'){delete p.weight;if(mode==='manual')selected=p.exercise;renderChoices()}else updatePlanTotal()}});$('prepText').onchange=()=>{settings.text=$('prepText').checked;saveSettings()};$('prepVoice').onchange=()=>{settings.voice=$('prepVoice').checked;saveSettings()};$('planRows').addEventListener('click',e=>{let b=e.target.closest('button');if(!b)return;let i=+b.dataset.i;if(b.dataset.step){let k=b.dataset.key,p=plan[i];p[k]=Math.max(1,Math.min(k==='sets'?10:50,(Number(p[k])||1)+Number(b.dataset.step)));renderChoices();return}if(b.dataset.move){let j=i+Number(b.dataset.move);if(j>=0&&j<plan.length){[plan[i],plan[j]]=[plan[j],plan[i]];renderChoices()}return}if(b.dataset.remove!==undefined&&plan.length>1){plan.splice(+b.dataset.remove,1);renderChoices()}});$('view').onchange=updateViewAdvice;$('matchActions').onclick=e=>{if(!current)return;let id=e.target.id;if(id==='confirmView'&&current.state==='viewcheck'){current.state=current.mode==='auto'&&current.source!=='self'?'matching':'active';current.matchLeft=3;current.cycleTick=0}else if(id==='simulateConflict'&&current.state==='matching'){current.state='uncertain'}else if(id==='confirmMatch'&&current.state==='uncertain'){current.state='active';current.cycleTick=0}else if(id==='manualMatch'&&current.state==='uncertain'){current.mode='manual';current.state='active';current.cycleTick=0}renderTraining()};$('manualTakeover').onclick=()=>{let c=current;if(!c||c.state==='finished')return;c.mode='manual';if(c.state==='rest'){c.state='between';c.paused=false}else if(['matching','uncertain'].includes(c.state)){c.state='active';c.cycleTick=0;c.paused=false}renderTraining()};$('cameraBtn').onclick=()=>camera();$('sessionInput').onchange=updateInputHint;$('startDemo').onclick=start;$('pauseBtn').onclick=()=>{if(!current)return;current.paused=!current.paused;if(current.paused&&current.state==='active'){forcedQuality=null;correctionUntil=0;$('correctionAlert').hidden=true;current.cycleTick=0;current.phase=0}renderTraining()};function closeGroup(c){let k='set-'+c.planIndex+'-'+c.set;if(!c.groupOutcomes[k])c.groupOutcomes[k]=c.setCount?'partial':'skipped'}
function manualAdvance(exercise=false){let c=current;if(!c||c.state==='finished'||exercise&&c.planIndex>=c.plan.length-1)return;let remaining=exercise?c.sets-c.set:0,partial=c.setCount<c.target&&!c.groupOutcomes['set-'+c.planIndex+'-'+c.set];if((partial||remaining)&&!confirm((partial?'本组尚未达到目标，已完成 '+c.setCount+' 次将保留。':'')+(remaining?' 将跳过本动作剩余 '+remaining+' 组。':'')+' 确认继续？'))return;closeGroup(c);if(exercise){for(let g=c.set+1;g<=c.sets;g++)c.groupOutcomes['set-'+c.planIndex+'-'+g]='skipped';c.set=c.sets}nextStep();if(c.state==='finished')stop()}
$('nextSet').onclick=()=>manualAdvance();$('nextExercise').onclick=()=>manualAdvance(true);$('stopBtn').onclick=()=>{if(current&&current.state!=='finished'&&!confirm('结束本次训练？已记录次数会保留，未完成组不会计为完成。'))return;stop()};
$('manualRep').onclick=()=>{let c=current;if(!c||c.source!=='self'||c.state!=='active'||c.paused||c.setCount>=c.target)return;let end=Math.max((c.lastManualEnd||0)+1,Math.round(performance.now()-c.sessionStart)),start=c.lastManualEnd??Math.max(0,end-1);let r={exercise:c.exercise,rep_id:'rep-'+(c.reps.length+1),attempt_index:c.reps.length+1,completed_index:c.reps.length+1,state:'completed',quality:'unknown',reason:'手动记录，未检测质量',start_ms:start,end_ms:end,set_id:'set-'+c.planIndex+'-'+c.set,view:c.view};c.lastManualEnd=end;c.reps.push(r);c.setCount++;if(c.setCount>=c.target)setComplete();renderTraining()};
document.querySelectorAll('[data-view-mode]').forEach(b=>b.onclick=()=>setView(b.dataset.viewMode));$('trainCamera').onclick=()=>camera();$('selfOpen').onclick=()=>camera();$('trainDevice').onchange=()=>camera($('trainDevice').value,true);$('mirrorView').onchange=syncCamera;$('demoSpeed').onchange=()=>{demoSpeed=+$('demoSpeed').value;$('demoTiming').textContent='示范：动作 '+(2/demoSpeed).toFixed(1)+' 秒 · 返回 '+(2/demoSpeed).toFixed(1)+' 秒'};$('demoPlay').onclick=()=>{demoPlaying=!demoPlaying;$('demoPlay').textContent=demoPlaying?'暂停示范':'播放示范'};$('filterSource').add(new Option('手动记录','self'));$('filterExercise').innerHTML='<option value="all">全部动作</option>'+Object.entries(EX).map(([k,v])=>`<option value="${k}">${v.name}</option>`).join('');$('filterExercise').onchange=renderHistory;$('filterSource').onchange=renderHistory;$('searchHistory').oninput=renderHistory;$('prevRep').onclick=()=>{stopReplay();replayIndex--;renderReplay()};$('nextRep').onclick=()=>{stopReplay();replayIndex++;renderReplay()};$('replayExercise').onchange=()=>{let k=$('replayExercise').value,i=activeRecord.reps.findIndex(x=>(x.set_id?x.set_id.split('-')[1]:'legacy')===k);if(i>=0){stopReplay();replayIndex=i;renderReplay()}};$('replayGroupButtons').onclick=e=>{let g=e.target.closest('[data-group]')?.dataset.group;if(g){$('replayGroup').value=g;$('replayGroup').onchange()}};$('replayGroup').onchange=()=>{stopReplay();let i=activeRecord?.reps.findIndex(x=>(x.set_id||'legacy')===$('replayGroup').value);if(i>=0){replayIndex=i;renderReplay()}};$('replaySlider').oninput=()=>{stopReplay();let t=Number($('replaySlider').value),i=activeRecord?.reps.findIndex(x=>t>=x.start_ms&&t<x.end_ms);if(i>=0&&i!==replayIndex){replayIndex=i;renderReplay()}replayPos=t;updateReplay()};$('playReplay').onclick=()=>{if(replayTimer){stopReplay();return}let rep=activeRecord?.reps[replayIndex];if(!rep)return;if(replayPos<rep.start_ms||replayPos>=rep.end_ms)replayPos=rep.start_ms;$('playReplay').textContent='暂停';replayTimer=setInterval(()=>{replayPos+=100;if(replayPos>=rep.end_ms){replayPos=rep.end_ms;stopReplay()}updateReplay()},100)};$('libraryStart').onclick=()=>{if(!Object.hasOwn(EX,libExercise))return;selected=libExercise;mode='manual';plan=[{exercise:selected,sets:3,target:10,view:'side'}];route('prepare')};$('clearData').onclick=()=>{if(confirm('确定清除本机演示训练记录？')){saved=[];activeRecord=null;let persisted=save();toast(persisted?'本地记录已清除':'已清除本页记录；浏览器存储不可用')}};window.addEventListener('hashchange',()=>route(location.hash.slice(1)));window.addEventListener('beforeunload',stopCamera);document.querySelectorAll('[data-setting]').forEach(b=>{b.classList.toggle('on',settings[b.dataset.setting]);b.setAttribute('aria-checked',String(settings[b.dataset.setting]))});$('importPlan').onclick=()=>{if($('planImport').value)loadPlan($('planImport').value);else toast('请选择一个训练计划')};$('saveCurrentPlan').onclick=savePlanFromPrepare;$('calPrev').onclick=()=>{calMonth=new Date(calMonth.getFullYear(),calMonth.getMonth()-1,1);renderCalendar()};$('calNext').onclick=()=>{calMonth=new Date(calMonth.getFullYear(),calMonth.getMonth()+1,1);renderCalendar()};$('calToday').onclick=()=>{calMonth=new Date();calSelected=new Date();if(!schedEdit)$('scheduleInputDate').value=dateKey(calSelected);renderCalendar()};['once','weekly','template'].forEach(k=>$('kind'+k[0].toUpperCase()+k.slice(1)).onclick=()=>{schedKind=k;renderSched()});$('scheduleAdd').onclick=()=>{if(schedPlan.length<12){schedPlan.push({exercise:'pushup',sets:3,target:10,view:'side'});renderSched()}};$('scheduleNew').onclick=newSched;$('scheduleSave').onclick=saveSched;$('scheduleRows').addEventListener('input',e=>{let k=e.target.dataset.sched;if(k){let p=schedPlan[+e.target.dataset.i];p[k]=['sets','target','weight'].includes(k)?e.target.valueAsNumber:e.target.value;if(k==='exercise'){delete p.weight;renderSched()}}});$('librarySearch').oninput=renderLibraryCards;document.addEventListener('click',e=>{let b=e.target.closest('button');if(!b)return;if(b.dataset.cal){calSelected=new Date(b.dataset.cal+'T00:00:00');calMonth=new Date(calSelected);if(!schedEdit)$('scheduleInputDate').value=dateKey(calSelected);renderCalendar()}if(b.dataset.weekday!==undefined){let d=+b.dataset.weekday;schedDays=schedDays.includes(d)?schedDays.filter(x=>x!==d):[...schedDays,d];renderSched()}if(b.dataset.schedremove!==undefined&&schedPlan.length>1){schedPlan.splice(+b.dataset.schedremove,1);renderSched()}if(b.dataset.loadplan)loadPlan(b.dataset.loadplan);if(b.dataset.editplan)editSched(b.dataset.editplan);if(b.dataset.deleteplan&&confirm('删除此训练计划？')){planStore=planStore.filter(x=>x.id!==b.dataset.deleteplan);persistPlans();if(schedEdit===b.dataset.deleteplan)newSched();renderCalendar()}if(b.dataset.libfilter){libFilter=b.dataset.libfilter;document.querySelectorAll('[data-libfilter]').forEach(x=>x.classList.toggle('active',x===b));renderLibraryCards()}if(b.dataset.lib)renderLibraryCards();if(b.dataset.report!==undefined){reportFilter=b.dataset.report;renderAnalysis()}});function openAdvice(selectMode=false){let ex=current?.exercise||plan[0].exercise,view=current?.view||'side';$('adviceTitle').textContent=EX[ex].name+' · 纠错与调整';$('adviceHint').textContent=selectMode?'选择一项模拟错误，下一次完整动作将记录该问题。':'检查项与建议示例；真实识别尚未接入。';$('adviceBody').innerHTML=checks(ex).map(r=>adviceHTML(r)+(selectMode?`<button class="btn outline small" data-demo-rule="${r.id}" ${r.views.includes(view)?'':'disabled'}>${r.views.includes(view)?'模拟此错误':'当前机位不适用'}</button>`:'')).join('');$('adviceDialog').showModal()};$('demoError').onclick=()=>{if(!current||current.state!=='active'||current.paused){toast('请在训练进行时体验纠错');return}openAdvice(true)};$('adviceBody').onclick=e=>{let id=e.target.closest('[data-demo-rule]')?.dataset.demoRule;if(!id||!current||current.state!=='active'||current.paused)return;forcedRule=checks(current.exercise).find(r=>r.id===id);if(!forcedRule)return;forcedQuality='fail';showCorrection(current.exercise,forcedRule);$('adviceDialog').close();toast('下一次完整动作将记录此模拟错误')};$('adviceClose').onclick=()=>$('adviceDialog').close();$('demoUnknown').onclick=()=>{if(!current||current.state!=='active'||current.paused){toast('请在训练进行时体验');return}forcedQuality='unknown';forcedRule=null;$('correctionAlert').hidden=true;toast('下一次完整动作将记录为无法判断')};$('dismissCorrection').onclick=()=>{$('correctionAlert').hidden=true;correctionUntil=0};$('trainingAdvice').onclick=()=>openAdvice(false);function setSettingsTab(tab){document.querySelectorAll('.settings-tab').forEach(b=>{let on=b.dataset.settingsTab===tab;b.classList.toggle('active',on);b.setAttribute('aria-selected',String(on))});document.querySelectorAll('.settings-section').forEach(s=>s.classList.toggle('active',s.id==='settings-'+tab+'-panel'))}document.querySelectorAll('[data-settings-tab]').forEach(b=>b.onclick=()=>setSettingsTab(b.dataset.settingsTab));document.querySelectorAll('[data-open-settingstab]').forEach(b=>b.onclick=()=>{route('settings');setSettingsTab(b.dataset.openSettingstab)});function photoUnavailable(){$('heroPhoto').classList.add('failed');document.getElementById('coverCredit').textContent='封面示意'}$('heroPhoto').addEventListener('error',photoUnavailable);if($('heroPhoto').complete&&!$('heroPhoto').naturalWidth)photoUnavailable();const originalCover=$('heroPhoto').src;try{let savedCover=localStorage.getItem('movesight-cover');if(savedCover){$('heroPhoto').src=savedCover;$('coverCredit').textContent='个人封面';$('heroPhoto').alt='个人训练照片'}}catch{};$('coverFile').onchange=()=>{let f=$('coverFile').files[0];if(!f)return;if(!f.type.startsWith('image/')||f.size>10*1024*1024){toast('请选择不超过 10MB 的图片');return}let reader=new FileReader();reader.onload=()=>{let im=new Image();im.onload=()=>{let cv=document.createElement('canvas'),scale=Math.min(1,1600/Math.max(im.width,im.height));cv.width=Math.round(im.width*scale);cv.height=Math.round(im.height*scale);cv.getContext('2d').drawImage(im,0,0,cv.width,cv.height);let data=cv.toDataURL('image/jpeg',.85);$('heroPhoto').src=data;$('heroPhoto').alt='个人训练照片';$('coverCredit').textContent='个人封面';try{localStorage.setItem('movesight-cover',data);toast('封面已保存')}catch{toast('封面已更换，本次页面有效')}};im.onerror=()=>toast('无法读取该图片');im.src=reader.result};reader.readAsDataURL(f)};heroPlaying=false;$('heroMotion').hidden=true;document.querySelector('.hero-image').hidden=false;newSched();refreshImport();applyTheme();setSettingsTab('prefs');exerciseCards('homeExercises');exerciseCards('libraryExercises',true);// Integration surface: keep D's prototype flow, bind only real sessions to Python.
if(window.MoveSightBridge){
  const bridge=window.MoveSightBridge;
  const legacy={renderTraining,renderAnalysis,renderHistory,renderReplay,updateReplay,stopReplay,route,stop,qualityLabel,renderChoices,updateHome,chooseRecord,syncCamera};
  const ui={
    get current(){return current},get activeRecord(){return activeRecord},get plan(){return plan},get mode(){return mode},
    get lastRoute(){return lastRoute},get replayIndex(){return replayIndex},get replayPos(){return replayPos},get reportFilter(){return reportFilter},
    setReplayPos(t){replayPos=t},duration,toast,allRecords,deletedRecord(){activeRecord=null;try{sessionStorage.removeItem('movesight-live-report')}catch{};route('history')},
    route(r){route(r)},stopCamera(){stopCamera()},renderTraining(){renderTraining()},
    begin(c){clearInterval(timer);timer=null;stopCamera();current=c;setView('both');route('training')},
    finish(rec){clearInterval(timer);timer=null;current=null;activeRecord=rec;reportFilter='all';try{sessionStorage.setItem('movesight-live-report',rec.id)}catch{};route('analysis')},
    recordsChanged(){
      let preferred;try{preferred=sessionStorage.getItem('movesight-live-report')}catch{}
      const found=(window.MoveSightLiveRecords||[]).find(r=>r.id===(activeRecord?.source==='live'?activeRecord.id:preferred));
      if(found)activeRecord=found;
      if(lastRoute==='history')renderHistory();if(lastRoute==='home')updateHome();if(lastRoute==='analysis')renderAnalysis();if(lastRoute==='replay')renderReplay();
    }
  };
  renderTraining=function(){legacy.renderTraining();bridge.afterTraining()};
  renderAnalysis=function(){legacy.renderAnalysis();bridge.afterAnalysis()};
  renderHistory=function(){legacy.renderHistory();bridge.afterHistory()};
  updateHome=function(){legacy.updateHome();bridge.afterHome()};
  renderReplay=function(){legacy.renderReplay();bridge.afterReplay()};
  updateReplay=function(){if(activeRecord?.source==='live'){bridge.updateReplay()}else legacy.updateReplay()};
  stopReplay=function(){legacy.stopReplay();if(activeRecord?.source==='live')bridge.resetReplay()};
  stop=function(){if(current?.source==='live')return bridge.end();return legacy.stop()};
  route=function(r,opts){bridge.onRoute(lastRoute,r);return legacy.route(r,opts)};
  renderChoices=function(){legacy.renderChoices();bridge.modeChanged()};
  syncCamera=function(){legacy.syncCamera();bridge.afterTraining()};
  chooseRecord=function(id,go){let rec=allRecords().find(x=>x.id===id);try{if(rec?.source==='live')sessionStorage.setItem('movesight-live-report',id);else sessionStorage.removeItem('movesight-live-report')}catch{};legacy.chooseRecord(id,go)};
  qualityLabel=function(q){let r=current?.source==='live'?current:!current&&['analysis','replay'].includes(lastRoute)&&activeRecord?.source==='live'?activeRecord:null;return r?bridge.quality(q,r.experimental):legacy.qualityLabel(q)};
  bridge.attach(ui);
}
route(location.hash.slice(1)||'home')})();
