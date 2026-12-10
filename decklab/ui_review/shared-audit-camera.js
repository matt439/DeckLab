'use strict';

async function installSyntheticCamera(page, portrait = false, initialCard = false) {
  await page.evaluate(({portrait, initialCard}) => {
    const start = window.auditOriginalOscillatorStart ||= OscillatorNode.prototype.start;
    window.auditCueNotes = [];
    window.auditDrawnFrames = 0;
    window.auditFixtureCard = initialCard;
    window.auditCardPose = null;
    window.auditVibrations = [];
    Object.defineProperty(navigator, 'vibrate', {configurable: true, value: pattern => {
      window.auditVibrations.push(pattern);
      return true;
    }});
    OscillatorNode.prototype.start = function (...args) {
      window.auditCueNotes.push(this.frequency.value);
      return start.apply(this, args);
    };
    navigator.mediaDevices.getUserMedia = async () => {
      const surface = document.createElement('canvas');
      surface.width = portrait ? 540 : 960; surface.height = portrait ? 960 : 540;
      const context = surface.getContext('2d');
      function paint() {
        const serial = ++window.auditDrawnFrames;
        if (window.auditFixtureCloseup) {
          context.fillStyle = '#262b28'; context.fillRect(0, 0, surface.width, surface.height);
          context.fillStyle = 'white'; context.font = 'bold 77px sans-serif';
          context.fillText('FDN • EN', 200, 305);
          window.auditFooterDrawn = true;
          return;
        }
        context.fillStyle = '#888'; context.fillRect(0, 0, surface.width, surface.height);
        if ((portrait || window.auditFixtureGlare) && !window.auditFixtureCard) return;
        context.save();
        if (portrait) {
          const pose = window.auditCardPose || {x: 56, y: 194, scale: 1};
          context.translate(pose.x, pose.y); context.rotate((pose.angle || 0) * Math.PI / 180); context.scale(pose.scale, pose.scale);
        }
        else { context.translate(194, 484); context.rotate(-Math.PI / 2); }
        context.fillStyle = '#e9e5cf'; context.fillRect(0, 0, 428, 572);
        context.fillStyle = '#557151'; context.fillRect(18, 50, 392, 340);
        context.strokeStyle = '#c8d5bb'; context.lineWidth = 6;
        for (let x = 40; x < 400; x += 24) {
          context.beginPath(); context.moveTo(x, 365); context.lineTo(410 - x, 70); context.stroke();
        }
        // Two visually distinct stacks. The central marker identifies which stack a retained
        // frame came from. The tiny frame counter makes distinct exposures observable in a burst.
        context.fillStyle = window.auditFixtureCard === 'red' ? '#c02b32' : '#385bc7';
        context.fillRect(164, 162, 100, 90);
        context.fillStyle = '#fff'; context.font = '14px monospace';
        context.fillText(String(serial), 323, 374);
        context.fillStyle = '#283529'; context.font = '19px sans-serif';
        context.fillText('Creature — Elf Druid', 18, 422);
        const mystic = portrait && window.auditFixtureCard === 'mystic';
        const name = window.auditFixtureCard?.name ?? (mystic ? 'Elvish Mystic' : 'Llanowar Elves');
        const collector = window.auditFixtureCard?.collector ?? (mystic ? '0002' : '0227');
        context.fillStyle = '#283529'; context.font = '25px sans-serif'; context.fillText(name, 20, 36);
        context.font = '16px sans-serif'; context.fillText(collector, 18, 547);
        if (window.auditFixtureGlare) {
          context.fillStyle = '#b4c6ad'; context.fillRect(15, 10, 398, 38);
          context.fillStyle = '#283529'; context.font = '25px sans-serif'; context.fillText(name, 20, 36);
          context.fillStyle = '#d4d6c2'; context.fillRect(18, 319, 392, 34);
          context.fillStyle = '#e9e5cf'; context.fillRect(18, 353, 392, 145);
          context.fillStyle = '#283529'; context.font = '19px sans-serif';
          context.fillText('Creature — Elf Druid', 24, 342); context.fillText('◆', 374, 342);
          context.fillStyle = '#212623'; context.fillRect(0, 509, 428, 63);
          context.fillStyle = '#e0ded3'; context.font = 'bold 14px monospace';
          context.fillText('R  0101', 20, 537); context.fillText('TST • EN', 20, 555);
          const spots = {title:[83,37], symbol:[382,335], collector:[61,542], art:[190,247]};
          const spot = spots[window.auditFixtureGlare];
          if (spot) {
            const [x, y] = spot;
            const centre = new DOMPoint(x, y).matrixTransform(context.getTransform());
            window.auditGlareCentre = [centre.x / surface.width, centre.y / surface.height];
            context.save();
            context.translate(x, y); context.scale(74, 54);
            const light = context.createRadialGradient(0, 0, 0, 0, 0, 1);
            light.addColorStop(0, '#fff'); light.addColorStop(.73, '#fff'); light.addColorStop(1, 'rgba(255,255,255,0)');
            context.fillStyle = light; context.fillRect(-1, -1, 2, 2); context.restore();
          }
        }
        context.restore();
      }
      // A camera opened over a card must contain its face even in the first frame.
      paint();
      const stream = surface.captureStream(15);
      const timer = setInterval(() => {
        if (stream.getVideoTracks()[0].readyState === 'ended') clearInterval(timer);
        else paint();
      }, 65);
      return stream;
    };
  }, {portrait, initialCard});
}

async function startSyntheticCamera(page, scan, portrait = false, initialCard = false) {
  await installSyntheticCamera(page, portrait, initialCard);
  await scan.getByRole('button', {name: 'Start live camera', exact: true}).click();
}

/** Hold the next ordinary fixture reply after recognition, until the test releases it. */
async function holdNextScanResponse(page) {
  await page.evaluate(() => {
    const original = window.fetch;
    const hold = new Promise(resolve => { window.releaseScannerResponse = resolve; });
    window.firstBurstAnswer = null;
    window.fetch = async function(input, options) {
      const url = new URL(typeof input === 'string' ? input : input.url, location.href);
      if (url.pathname !== '/api/collection/scan') return original.call(this, input, options);
      window.fetch = original;
      const response = await original.call(this, input, options);
      window.firstBurstAnswer = await response.clone().json();
      await hold;
      return response;
    };
  });
}

module.exports = {installSyntheticCamera, startSyntheticCamera, holdNextScanResponse};
