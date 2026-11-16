"""Browser integration with explicit synthetic A, real B/C, and fake ASR response.
Not a physical-camera, physical-microphone, or speech accuracy test.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"src"),str(ROOT/"tests"/"support")]
from web_fixture_server import SyntheticSource, SyntheticPose
from movesight.application.storage import Store
from movesight.application.server import LocalServer
from playwright.sync_api import sync_playwright, expect
from time import monotonic
import re

def wait_check(page,expression,timeout=10):
    deadline=monotonic()+timeout
    while monotonic()<deadline:
        if page.evaluate(expression): return
        page.wait_for_timeout(100)
    raise AssertionError('Browser condition timed out: '+expression)

class LongFixtureSource(SyntheticSource):
    def open(self,spec,sid,origin):
        super().open(spec,sid,origin)
        self.angles += [170]*600  # leave ample time for browser interactions

def main():
    with TemporaryDirectory() as d:
        store=Store(d)
        store.add_upload('synthetic','Synthetic test input only','uploads/synthetic.fixture')
        server=LocalServer(("127.0.0.1",0),store,"unused",ROOT/"web",
            source_factory=LongFixtureSource,pose_factory=SyntheticPose,realtime=False,synthetic=True)
        server.asr=SimpleNamespace(status=lambda:{"available":True},
             decode=lambda pcm:{"text":"动见下一组","offline":True})
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        url=f"http://127.0.0.1:{server.server_port}/"
        out=Path("outputs/d-browser-qa");out.mkdir(parents=True,exist_ok=True)
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True,args=["--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream"])
                context=browser.new_context(viewport={"width":1440,"height":950},permissions=["microphone","camera"])
                page=context.new_page()
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.on("dialog",lambda d:d.accept())
                page.goto(url)
                page.locator(".nav button[data-route=prepare]").click()
                expect(page.locator('#liveServiceStatus')).to_contain_text('合成联调服务',timeout=10000)
                page.locator("#sessionInput").select_option("live")
                # Camera preview is available before training and settings use the same preference.
                page.locator("#liveInput").select_option("camera")
                page.locator("#cameraBtn").click()
                wait_check(page,"()=>document.getElementById('cameraVideo').srcObject?.active")
                page.evaluate("()=>window.qaPreviewTracks=document.getElementById('cameraVideo').srcObject.getTracks()")
                page.locator("#prepDeviceSettings").click()
                expect(page.locator("#settings-camera-panel")).to_be_visible()
                assert page.evaluate("window.qaPreviewTracks.every(t=>t.readyState==='ended')")
                page.locator("#devicePreview").click()
                wait_check(page,"()=>document.getElementById('deviceVideo').srcObject?.active")
                page.evaluate("()=>window.qaDeviceTracks=document.getElementById('deviceVideo').srcObject.getTracks()")
                page.locator("#deviceMirror").uncheck()
                expect(page.locator("#deviceVideo")).to_have_attribute("style",re.compile("none"))
                page.locator("#deviceView").select_option("left_side")
                page.locator("#deviceTrainingCamera").select_option("1")
                page.locator("#deviceRecording").check()
                page.locator("#deviceMic").click()
                expect(page.locator("#deviceMicMeter")).to_be_visible(timeout=10000)
                page.screenshot(path=str(out/"device-dark.png"),full_page=True)
                page.locator("#themeToggle").click()
                page.screenshot(path=str(out/"device-light.png"),full_page=True)
                page.locator("[data-settings-tab=help]").click()
                assert page.evaluate("window.qaDeviceTracks.every(t=>t.readyState==='ended')")
                expect(page.locator("#deviceMicMeter")).not_to_be_visible()
                page.locator("#settings-help-panel [data-help=camera]").click()
                expect(page.locator("#deviceHelpDialog")).to_be_visible()
                expect(page.locator("#deviceHelpBody")).to_contain_text("正面")
                page.locator("#deviceHelpClose").click()
                page.locator(".nav button[data-route=prepare]").click()
                assert page.locator("#liveView").input_value()=="left_side"
                assert page.locator("#liveCamera").input_value()=="1"
                assert not page.locator("#livePrepMirror").is_checked()
                assert page.locator("#liveRecording").is_checked()
                # Reload confirms persistent preferences. Reset recording for the synthetic run.
                page.reload()
                expect(page.locator("#liveServiceStatus")).to_contain_text("合成联调服务",timeout=10000)
                assert page.locator("#liveCamera").input_value()=="1"
                page.locator("#liveRecording").uncheck()
                page.locator("#liveInput").select_option("video")
                page.locator("#liveUploaded").select_option('synthetic')
                page.locator("#liveView").select_option("left_side")
                page.locator("#startDemo").click()
                try:
                    page.locator('#page-training.active').wait_for(timeout=10000)
                except Exception:
                    page.screenshot(path=str(out/'startup-failure.png'),full_page=True)
                    print('Startup state:',page.evaluate("async()=>{const s=await (await fetch('/api/state')).json();return {status:s.status,detail:s.detail,active:document.querySelector('.page.active')?.id,toast:document.querySelector('#toast')?.textContent}}"))
                    print('Browser errors:',errors)
                    raise
                expect(page.locator('#liveFrame')).to_have_attribute('src',re.compile(r'^data:image/jpeg'),timeout=10000)
                page.locator("#liveMirror").wait_for()
                assert page.locator("#liveMicToggle").is_disabled(), "Synthetic service must not pretend physical ASR"
                before=page.locator("#liveFrame").evaluate("e=>e.style.transform")
                page.locator("#liveMirror").click()
                expect(page.locator('#liveFrame')).to_have_attribute('style',re.compile(r'scaleX\(-1\)' if before=='none' else 'none'),timeout=5000)
                assert page.locator("#liveDiagnostics").is_visible()
                assert "左侧面" in page.locator("#liveDiagnostics").inner_text()
                page.screenshot(path=str(out/"training.png"))
                page.locator("#themeToggle").click()
                page.screenshot(path=str(out/"training-other-theme.png"))
                page.set_viewport_size({"width":390,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), "mobile overflow"
                page.screenshot(path=str(out/"training-mobile.png"),full_page=True)
                page.locator("#stopBtn").click()
                page.locator("#page-analysis.active").wait_for(timeout=10000)
                assert not page.locator("#liveMirror").is_visible()
                # Exercise the actual browser capture module with explicit fake microphone.
                page.set_viewport_size({"width":1440,"height":950})
                page.evaluate("""async()=>{
                    const token=(await (await fetch('/api/bootstrap')).json()).token;
                    const button=document.createElement('button');button.id='qaMic';button.textContent='QA fake microphone';document.body.append(button);
                    window.qaResult=null;window.qaStatus='';
                    window.qaVoice=new MoveSightVoice.VoiceInput({
                        status:()=>Promise.resolve({available:true}),
                        recognize:async body=>{const r=await fetch('/api/voice/recognize',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-MoveSight-Token':token},body});return r.json();},
                        blocked:()=>false,key:()=> 'qa-context',message:t=>window.qaStatus=t,result:t=>window.qaResult=t});
                    button.onclick=()=>window.qaVoice.start();
                }""")
                page.locator("#qaMic").click()
                wait_check(page,'()=>window.qaVoice.node!==null')
                page.evaluate("""()=>{const v=window.qaVoice;v.node.port.onmessage=null;v.reset();const rate=v.context.sampleRate;const loud=new Float32Array(Math.floor(rate*.1)).fill(.1);const quiet=new Float32Array(Math.floor(rate*.1));for(let i=0;i<4;i++)v.consume(loud,rate);for(let i=0;i<6;i++)v.consume(quiet,rate);}""")
                wait_check(page,"()=>window.qaResult==='动见下一组'")
                page.evaluate("()=>{window.qaTracks=window.qaVoice.stream.getTracks();window.qaVoice.stop();}")
                assert page.evaluate("window.qaTracks.every(t=>t.readyState==='ended')")
                assert not errors, errors
                # Exercise real-mode preflight UI without starting a physical camera session.
                pre=browser.new_context(viewport={"width":1440,"height":950},permissions=["camera"])
                prepage=pre.new_page()
                def nonsynthetic_boot(route):
                    response=route.fetch()
                    data=response.json();data["synthetic_fixture"]=False
                    route.fulfill(response=response,json=data)
                prepage.route("**/api/bootstrap",nonsynthetic_boot)
                prepage.goto(url)
                prepage.locator(".nav button[data-route=prepare]").click()
                expect(prepage.locator("#liveServiceStatus")).to_contain_text("已连接本机")
                prepage.locator("#liveView").select_option("front")
                prepage.locator("#startDemo").click()
                expect(prepage.locator("#preflightDialog")).to_be_visible()
                expect(prepage.locator("#preflightStart")).to_have_text("确认，仅观察")
                assert prepage.locator("#preflightSkip").is_disabled()
                prepage.locator("#preflightView").select_option("left_side")
                expect(prepage.locator("#preflightStart")).to_have_text("确认并开始")
                prepage.locator("#preflightPreview").click()
                wait_check(prepage,"()=>document.getElementById('preflightVideo').srcObject?.active")
                prepage.screenshot(path=str(out/"preflight-dark.png"))
                prepage.locator("#preflightClose").click()
                expect(prepage.locator("#preflightDialog")).not_to_be_visible()
                prepage.locator(".nav button[data-route=home]").click()
                assert prepage.evaluate("!document.getElementById('cameraVideo').srcObject")
                pre.close()
                browser.close()
                print("PASS: synthetic live UI, mirror, diagnostics, both themes, mobile, stop/report, fake mic capture/PCM/local HTTP/release")
        finally:
            server.shutdown();server.close();store.close();thread.join(5)
if __name__=="__main__":
    main()
