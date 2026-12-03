(() => {
  'use strict';
  async function open(facing = 'user', deviceId = '') {
    const media = navigator.mediaDevices;
    if (!media?.getUserMedia) throw Error('请通过 HTTPS 或本机 localhost 打开网页。');
    const base = {width: {ideal: 960}, height: {ideal: 720}, frameRate: {ideal: 24, max: 30}};
    const select = deviceId ? {deviceId: {exact: deviceId}} : {facingMode: {exact: facing}};
    const request = choice => media.getUserMedia({video: {...base, ...choice}, audio: false});
    try {
      return await request(select);
    } catch (error) {
      if (!['OverconstrainedError', 'NotFoundError'].includes(error.name)) throw error;
      if (deviceId) throw Error('该摄像头不可用，请重新选择。');
      if (facing === 'environment') throw Error('没有找到后置摄像头，请切回前置或选择设备。');
      return await request({facingMode: {ideal: 'user'}});
    }
  }
  function message(error) {
    return ({
      NotAllowedError: '请在浏览器的网站设置中允许摄像头权限。',
      NotReadableError: '摄像头可能被其他应用占用。关闭相机或会议应用后重试。',
      NotFoundError: '未找到摄像头，请检查设备连接。',
      AbortError: '摄像头未能启动，请重试。',
    })[error.name] || error.message || '无法启动摄像头。';
  }
  window.MoveSightCamera = {open, message};
})();
