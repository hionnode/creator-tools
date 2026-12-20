/* Loading-state scenes. One SVG scene per place the server or your agent
 * works in the background, animated with anime.js (ui/vendor/anime.umd.min.js, MIT). Loaders.mount(el, name, data)
 * draws the scene, Loaders.update(el, data) feeds it real progress, Loaders.unmount(el) reverts every timeline so a
 * swapped screen never keeps animating a detached node. prefers-reduced-motion → the static scene and the copy only.
 */
'use strict';

const Loaders = (() => {
  const REDUCED = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const A = window.anime;
  const E = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const set = (sel, root, v) => { const els = root.querySelectorAll(sel); if (els.length) A.utils.set(els, v); };
  const q = (root, sel) => root.querySelector(sel);
  const qa = (root, sel) => Array.from(root.querySelectorAll(sel));
  const MONO = 'JetBrains Mono, monospace', SANS = 'Instrument Sans, sans-serif', DISP = 'Bricolage Grotesque, sans-serif';

  const scenes = {
    listing: {
      title: 'Listing the channel', where: 'this computer', dur: 'seconds', copy: 'Listing the channel…', sub: 'oldest first · rel-perf needs the whole list',
      svg: () => { let g = ''; for (let i = 0; i < 24; i++) { const x = 60 + (i % 8) * 56, y = 30 + Math.floor(i / 8) * 58; g += `<g class='l2c' style='transform-box:fill-box;transform-origin:center'><rect x='${x}' y='${y}' width='48' height='30' rx='4' fill='#26262b'/><rect class='l2p' x='${x + 4}' y='${y + 4}' width='16' height='7' rx='2' fill='${['#48d597', '#f0a742', '#ff7a7a', '#a3a39f'][i % 4]}'/><rect x='${x}' y='${y + 34}' width='${28 + (i * 7) % 20}' height='4' rx='2' fill='#3a3a40'/></g>`; } return g + `<text class='l2n' x='280' y='226' text-anchor='middle' fill='#a3a39f' font-family='${MONO}' font-size='12'>0 videos</text>`; },
      start(root, data) {
        set('.l2c', root, { opacity: 0, scale: .6 }); set('.l2p', root, { opacity: 0 });
        const el = q(root, '.l2n'); const n = { v: 0 }; const total = data?.total || 430;
        const tl = A.createTimeline({ loop: !data?.live, defaults: { ease: 'outBack' } });
        tl.add(qa(root, '.l2c'), { opacity: [0, 1], scale: [.6, 1], duration: 420, delay: A.stagger(70, { grid: [8, 3], from: 'first' }) })
          .add(n, { v: total, duration: 2200, ease: 'outQuad', modifier: A.utils.round(0), onUpdate: () => { if (!data?.live) el.textContent = `${n.v} of ${total} videos`; } }, 0)
          .add(qa(root, '.l2p'), { opacity: [0, 1], duration: 300, delay: A.stagger(30) }, 2000);
        if (!data?.live) tl.add(qa(root, '.l2c'), { opacity: 0, duration: 400, delay: 1200 }, '+=400');
        return [tl];
      },
      update(root, data) { const el = q(root, '.l2n'); if (el && data.n != null) el.textContent = data.total ? `${data.n} of ${data.total} videos` : `${data.n} videos`; },
    },
    fetch: {
      title: 'Fetching details', where: 'this computer', dur: '~20 s', copy: 'Fetching details on this computer…', sub: 'metadata · thumbnail · captions · comments',
      svg: () => { const tile = (x, inner) => `<g class='l4s' transform='translate(${x} 60)'><rect x='0' y='0' width='72' height='72' rx='12' fill='#19191d' stroke='#2c2c32'/>${inner}<circle class='l4k' cx='64' cy='8' r='8' fill='#48d597' opacity='0'/></g>`; return tile(70, `<path d='M20 24h32M20 36h32M20 48h20' stroke='#d6d6d2' stroke-width='3' stroke-linecap='round'/>`) + tile(186, `<rect x='16' y='18' width='40' height='36' rx='3' fill='none' stroke='#d6d6d2' stroke-width='3'/><path d='M20 48l12-12 8 8 6-6 10 10' stroke='#d6d6d2' stroke-width='3' fill='none' stroke-linejoin='round'/>`) + tile(302, `<rect x='14' y='22' width='44' height='28' rx='4' fill='none' stroke='#d6d6d2' stroke-width='3'/><text x='36' y='42' text-anchor='middle' fill='#d6d6d2' font-family='${MONO}' font-size='13' font-weight='700'>CC</text>`) + tile(418, `<path d='M18 24h30a6 6 0 0 1 6 6v10a6 6 0 0 1-6 6H30l-8 8v-8h-4a6 6 0 0 1-6-6V30a6 6 0 0 1 6-6z' fill='none' stroke='#d6d6d2' stroke-width='3'/>`) + `<rect x='70' y='160' width='420' height='6' rx='3' fill='#26262b'/><rect class='l4bar' x='70' y='160' width='420' height='6' rx='3' fill='#ffd24a' style='transform-box:fill-box;transform-origin:left center'/><text class='l4t' x='280' y='200' text-anchor='middle' fill='#6f6f75' font-family='${SANS}' font-size='13'>metadata · thumbnail · captions · comments</text>`; },
      STAGES: ['metadata', 'thumbnail', 'captions', 'comments'],
      start(root, data) {
        set('.l4s', root, { opacity: .35 }); set('.l4bar', root, { scaleX: 0 });
        if (data?.live) return [];
        const tl = A.createTimeline({ loop: true, defaults: { ease: 'outCubic' } });
        const tiles = qa(root, '.l4s');
        tiles.forEach((t, i) => { tl.add(t, { opacity: 1, duration: 300 }, i * 1100).add(t.querySelector('.l4k'), { opacity: [0, 1], duration: 250 }, i * 1100 + 800).add(q(root, '.l4bar'), { scaleX: (i + 1) / 4, duration: 900 }, i * 1100); });
        tl.add(tiles, { opacity: .35, duration: 400 }, '+=1200').add(qa(root, '.l4k'), { opacity: 0, duration: 200 }, '<').add(q(root, '.l4bar'), { scaleX: 0, duration: 300 }, '<');
        return [tl];
      },
      update(root, data) {
        const i = Math.max(0, this.STAGES.indexOf(data.stage)); const tiles = qa(root, '.l4s');
        tiles.forEach((t, k) => { A.animate(t, { opacity: k <= i ? 1 : .35, duration: 300 }); A.animate(t.querySelector('.l4k'), { opacity: k < i || data.done ? 1 : 0, duration: 250 }); });
        A.animate(q(root, '.l4bar'), { scaleX: data.done ? 1 : (i + .5) / 4, duration: 600, ease: 'outCubic' });
        if (data.msg) q(root, '.l4t').textContent = data.msg;
      },
    },
    analysts: {
      title: 'Analysts scoring', where: 'your agent', dur: '~2 min · in parallel', copy: 'Your agent is reading…', sub: 'five analysts, each with its own rubric',
      NAMES: ['packaging', 'hook', 'script', 'tone', 'audience'], LABELS: ['Packaging', 'Hook', 'Script', 'Tone', 'Audience'],
      svg() { return this.NAMES.map((n, i) => { const x = 28 + i * 104; return `<g class='l5c' data-n='${n}'><rect x='${x}' y='20' width='92' height='200' rx='10' fill='#19191d' stroke='#2c2c32'/><text x='${x + 46}' y='42' text-anchor='middle' fill='#a3a39f' font-family='${SANS}' font-size='12'>${this.LABELS[i]}</text>${[0, 1, 2, 3, 4, 5].map((k) => `<rect x='${x + 14}' y='${58 + k * 11}' width='${40 + ((i * 3 + k * 7) % 24)}' height='4' rx='2' fill='#3a3a40'/>`).join('')}<rect class='l5scan' x='${x + 10}' y='54' width='72' height='10' rx='3' fill='#ffd24a' opacity='.35'/><circle cx='${x + 46}' cy='170' r='24' fill='none' stroke='#26262b' stroke-width='5'/><circle class='l5dial' cx='${x + 46}' cy='170' r='24' fill='none' stroke='#ffd24a' stroke-width='5' stroke-linecap='round' stroke-dasharray='151' stroke-dashoffset='151' transform='rotate(-90 ${x + 46} 170)'/><text class='l5num' x='${x + 46}' y='175' text-anchor='middle' fill='#ececea' font-family='${DISP}' font-size='16' font-weight='700'>—</text></g>`; }).join(''); },
      start(root, data) {
        const anims = []; const scores = [4.5, 4.6, 6.0, 5.2, 4.8];
        qa(root, '.l5c').forEach((c, i) => {
          const scan = c.querySelector('.l5scan');
          const reading = A.animate(scan, { y: [54, 116], duration: 1400, loop: true, alternate: true, ease: 'inOutSine', delay: i * 200 }); anims.push(reading); c._reading = reading;
          if (!data?.live) anims.push(A.createTimer({ duration: 2500 + i * 1800, onComplete: () => this.finish(c, scores[i]) }));
        });
        return anims;
      },
      finish(c, score) { if (c._done) return; c._done = true; c._reading?.pause(); A.animate(c.querySelector('.l5scan'), { opacity: 0, duration: 300 }); A.animate(c.querySelector('.l5dial'), { strokeDashoffset: 151 - 151 * (score / 10), duration: 900, ease: 'outCubic' }); const o = { v: 0 }, num = c.querySelector('.l5num'); A.animate(o, { v: score, duration: 900, ease: 'outCubic', onUpdate: () => { num.textContent = o.v.toFixed(1); } }); },
      update(root, data) {
        for (const c of qa(root, '.l5c')) {
          const st = (data.analysts || {})[c.dataset.n]; if (!st) continue;
          if (st.status === 'done' && st.score != null) this.finish(c, +st.score);
          else if (st.status === 'queued' || st.status === 'none') { c._reading?.pause(); A.utils.set(c.querySelector('.l5scan'), { opacity: .12 }); }
          else if (st.status === 'running' && !c._done) { A.utils.set(c.querySelector('.l5scan'), { opacity: .35 }); c._reading?.play(); }
        }
      },
    },
    ingest: {
      title: 'Preparing the video for reels', where: 'this computer', dur: '1–4 min', copy: 'Getting the video ready…', sub: 'download → 720p proxy → shot boundaries → transcript',
      svg: () => { let f = '', t = '', w = ''; for (let i = 0; i < 10; i++) f += `<rect class='l6fr' x='${38 + i * 49}' y='52' width='42' height='66' rx='3' fill='#26262b'/>`; [2, 3, 5, 6, 8].forEach((k) => { t += `<rect class='l6tk' x='${36 + k * 49}' y='36' width='3' height='98' fill='#ffd24a' style='transform-box:fill-box;transform-origin:center top'/>`; }); for (let i = 0; i < 40; i++) w += `<rect class='l6wb' x='${34 + i * 12.4}' y='150' width='6' height='${8 + ((i * 37) % 26)}' rx='2' fill='#8fb8ff' style='transform-box:fill-box;transform-origin:center bottom'/>`; return `<rect x='30' y='40' width='500' height='90' rx='6' fill='#0e0e10' stroke='#2c2c32'/>${f}${t}${w}<text class='l6p' x='280' y='215' text-anchor='middle' fill='#a3a39f' font-family='${MONO}' font-size='12'>download 0%</text>`; },
      start(root, data) {
        set('.l6tk', root, { scaleY: 0 }); set('.l6wb', root, { scaleY: 0 });
        if (data?.live) return [];
        const p = { v: 0 }, pt = q(root, '.l6p');
        const tl = A.createTimeline({ loop: true, defaults: { ease: 'outCubic' } });
        tl.add(qa(root, '.l6fr'), { fill: ['#26262b', '#4a4a52'], duration: 500, delay: A.stagger(260) })
          .add(p, { v: 100, duration: 2600, ease: 'linear', modifier: A.utils.round(0), onUpdate: () => { pt.textContent = 'download ' + p.v + '%'; } }, 0)
          .add(pt, { opacity: [1, 0], duration: 200, onComplete: () => { pt.textContent = 'shot boundaries'; } }, '+=100').add(pt, { opacity: 1, duration: 200 })
          .add(qa(root, '.l6tk'), { scaleY: [0, 1], duration: 350, ease: 'outBack', delay: A.stagger(180) }, '<')
          .add(pt, { opacity: [1, 0], duration: 200, onComplete: () => { pt.textContent = 'transcript'; } }, '+=300').add(pt, { opacity: 1, duration: 200 })
          .add(qa(root, '.l6wb'), { scaleY: [0, 1], duration: 400, delay: A.stagger(30) }, '<')
          .add(qa(root, '.l6fr'), { fill: '#26262b', duration: 400, delay: 1400 }, '+=200').add(qa(root, '.l6tk'), { scaleY: 0, duration: 200 }, '<').add(qa(root, '.l6wb'), { scaleY: 0, duration: 200 }, '<').add(pt, { opacity: 0, duration: 100, onComplete: () => { pt.textContent = 'download 0%'; } }, '<').add(pt, { opacity: 1, duration: 100 });
        return [tl];
      },
      STAGES: ['download', 'proxy', 'shots', 'transcript', 'done'],
      update(root, data) {
        const i = Math.max(0, this.STAGES.indexOf(data.stage)); const pct = data.stage === 'download' ? (data.pct || 0) : 100;
        qa(root, '.l6fr').forEach((f, k) => A.animate(f, { fill: k < Math.ceil(pct / 10) ? '#4a4a52' : '#26262b', duration: 300 }));
        if (i >= 2) A.animate(qa(root, '.l6tk'), { scaleY: 1, duration: 350, ease: 'outBack', delay: A.stagger(120) });
        if (i >= 3) A.animate(qa(root, '.l6wb'), { scaleY: 1, duration: 400, delay: A.stagger(25) });
        q(root, '.l6p').textContent = data.msg || (data.stage === 'download' ? `download ${pct}%` : data.stage);
      },
    },
    transcribe: {
      title: 'Transcribing', where: 'ElevenLabs or local Whisper', dur: '30 s – 3 min', copy: 'Listening to the audio…', sub: 'words with timestamps, so cuts land on word edges',
      svg: (data) => { let w = ''; for (let i = 0; i < 44; i++) w += `<rect class='l7b' x='${36 + i * 11.2}' y='${100 - (6 + ((i * 53) % 40)) / 2}' width='6' height='${6 + ((i * 53) % 40)}' rx='3' fill='#8fb8ff' style='transform-box:fill-box;transform-origin:center'/>`; const ws = data?.words || ['every', 'cut', 'lands', 'on', 'a', 'word']; let x = 60, g = ''; ws.forEach((t, i) => { const wd = 18 + t.length * 10; g += `<g class='l7wd' style='transform-box:fill-box;transform-origin:center'><rect x='${x}' y='150' width='${wd}' height='34' rx='6' fill='#19191d' stroke='#2c2c32'/><text x='${x + wd / 2}' y='173' text-anchor='middle' fill='#ececea' font-family='${SANS}' font-size='15'>${E(t)}</text><text x='${x + wd / 2}' y='200' text-anchor='middle' fill='#6f6f75' font-family='${MONO}' font-size='10'>${(i * 0.42).toFixed(2)}s</text></g>`; x += wd + 8; }); return w + g; },
      start(root) {
        set('.l7wd', root, { opacity: 0, translateY: 12 });
        const wave = A.animate(qa(root, '.l7b'), { scaleY: [.3, 1.4], duration: 600, loop: true, alternate: true, ease: 'inOutSine', delay: A.stagger(40, { from: 'center' }) });
        const tl = A.createTimeline({ loop: true, defaults: { ease: 'outCubic' } });
        tl.add(qa(root, '.l7wd'), { opacity: 1, translateY: 0, duration: 420, delay: A.stagger(380) }, 1200).add(qa(root, '.l7wd'), { opacity: 0, duration: 300, delay: A.stagger(40) }, '+=1600');
        return [wave, tl];
      },
    },
    choose: {
      title: 'Choosing candidates', where: 'your agent', dur: '30–60 s', copy: 'Choosing candidates…', sub: 'reading the transcript for moments that stand alone',
      svg: () => { let c = '', l = ''; for (let i = 0; i < 24; i++) c += `<rect x='40' y='${26 + i * 16}' width='${120 + ((i * 61) % 160)}' height='6' rx='3' fill='${[3, 7, 12, 17].includes(i) ? '#d6d6d2' : '#3a3a40'}'/>`; for (let i = 0; i < 5; i++) l += `<g class='l8it' style='transform-box:fill-box;transform-origin:center'><rect x='370' y='${56 + i * 32}' width='150' height='24' rx='5' fill='#19191d' stroke='#2c5a45'/><text x='382' y='${72 + i * 32}' fill='#a3a39f' font-family='${MONO}' font-size='11'>${i + 1}</text><rect x='398' y='${65 + i * 32}' width='${70 + (i * 23) % 40}' height='6' rx='3' fill='#d6d6d2'/></g>`; return `<clipPath id='l8clip'><rect x='30' y='20' width='300' height='200'/></clipPath><g clip-path='url(#l8clip)'><g class='l8col'>${c}</g></g><rect class='l8lens' x='26' y='60' width='308' height='22' rx='4' fill='#ffd24a' opacity='.18'/>${l}<text x='440' y='40' text-anchor='middle' fill='#a3a39f' font-family='${SANS}' font-size='12'>proposed</text>`; },
      start(root) {
        set('.l8it', root, { opacity: 0, translateX: -60 });
        const tl = A.createTimeline({ loop: true, defaults: { ease: 'outCubic' } });
        tl.add(q(root, '.l8col'), { translateY: [0, -190], duration: 5000, ease: 'linear' }, 0).add(q(root, '.l8lens'), { y: [60, 190], duration: 5000, ease: 'inOutSine' }, 0)
          .add(qa(root, '.l8it'), { opacity: 1, translateX: 0, duration: 500, delay: A.stagger(900) }, 700).add(qa(root, '.l8it'), { opacity: 0, duration: 300 }, '+=800');
        return [tl];
      },
    },
    plan: {
      title: 'Planning the cuts', where: 'this computer', dur: '~30 s', copy: 'Framing each clip…', sub: 'tracking the face so the 9:16 crop follows it',
      svg: () => `<rect x='40' y='30' width='320' height='180' rx='6' fill='#0e0e10' stroke='#2c2c32'/><path class='l9path' d='M110 110 C 160 70, 220 150, 290 100' fill='none' stroke='none'/><circle class='l9face' cx='0' cy='0' r='22' fill='#3a2f4d' stroke='#d9c9ff' stroke-width='2'/><rect class='l9crop' x='-50' y='-86' width='100' height='178' rx='3' fill='none' stroke='#ffd24a' stroke-width='2'/><g transform='translate(410 30)'><rect x='0' y='0' width='100' height='180' rx='8' fill='#0e0e10' stroke='#2c2c32'/><circle class='l9pf' cx='50' cy='70' r='22' fill='#3a2f4d' stroke='#d9c9ff' stroke-width='2'/><g class='l9cap' style='transform-box:fill-box;transform-origin:center'><rect x='14' y='128' width='72' height='18' rx='4' fill='#ffd24a'/><text x='50' y='141' text-anchor='middle' fill='#1a1400' font-family='${DISP}' font-size='11' font-weight='700'>caption</text></g></g><text class='l9t' x='200' y='232' text-anchor='middle' fill='#6f6f75' font-family='${SANS}' font-size='12'>face tracking · mixed framing</text>`,
      start(root) {
        const mp = A.svg.createMotionPath(q(root, '.l9path')); set('.l9cap', root, { opacity: 0, scale: .6 });
        return [A.animate(q(root, '.l9face'), { translateX: mp.translateX, translateY: mp.translateY, duration: 3200, loop: true, alternate: true, ease: 'inOutSine' }),
          A.animate(q(root, '.l9crop'), { translateX: mp.translateX, translateY: mp.translateY, duration: 3200, loop: true, alternate: true, ease: 'inOutSine', delay: 220 }),
          A.animate(q(root, '.l9pf'), { cx: [44, 56], duration: 3200, loop: true, alternate: true, ease: 'inOutSine' }),
          A.animate(q(root, '.l9cap'), { opacity: [0, 1], scale: [.6, 1], duration: 500, ease: 'outBack', loop: true, loopDelay: 2200, delay: 1200 })];
      },
      update(root, data) { if (data.msg) q(root, '.l9t').textContent = data.msg; },
    },
    notes: {
      title: 'Reading your notes', where: 'your agent', dur: '~30 s', copy: 'Your agent is reading your notes…', sub: 'it revises the cuts and reopens this page',
      svg: () => { let g = ''; for (let i = 0; i < 6; i++) g += `<rect x='52' y='${76 + i * 16}' width='${200 + ((i * 47) % 110)}' height='6' rx='3' fill='#3a3a40'/>`; return `<rect x='40' y='60' width='340' height='120' rx='6' fill='#0e0e10' stroke='#2c2c32'/>${g}<rect class='l10in' x='90' y='50' width='3' height='140' fill='#ffd24a'/><rect class='l10out' x='250' y='50' width='3' height='140' fill='#ffd24a'/><text class='l10inl' x='90' y='44' text-anchor='middle' fill='#ffd24a' font-family='${MONO}' font-size='10'>IN</text><text class='l10outl' x='250' y='44' text-anchor='middle' fill='#ffd24a' font-family='${MONO}' font-size='10'>OUT</text><g class='l10note' style='transform-box:fill-box;transform-origin:center'><rect x='400' y='70' width='130' height='70' rx='8' fill='#19191d' stroke='#f0a742'/><text x='412' y='92' fill='#ececea' font-family='${SANS}' font-size='12'>end after the</text><text x='412' y='110' fill='#ececea' font-family='${SANS}' font-size='12'>laugh, not before</text><text x='412' y='130' fill='#6f6f75' font-family='${MONO}' font-size='10'>your note</text></g><g class='l10badge' style='transform-box:fill-box;transform-origin:center'><rect x='320' y='190' width='70' height='22' rx='11' fill='#c9a7ff'/><text class='l10round' x='355' y='205' text-anchor='middle' fill='#1a1030' font-family='${MONO}' font-size='11' font-weight='500'>round 2</text></g>`; },
      start(root, data) {
        set('.l10badge', root, { opacity: 0, scale: .5 }); if (data?.round) q(root, '.l10round').textContent = 'round ' + data.round;
        const sp = 'spring(1, 70, 10, 0)';
        const tl = A.createTimeline({ loop: true });
        tl.add(q(root, '.l10note'), { translateX: [80, 0], opacity: [0, 1], duration: 600, ease: 'outCubic' })
          .add(q(root, '.l10out'), { x: [250, 318], duration: 900, ease: sp }, '+=500').add(q(root, '.l10outl'), { x: [250, 318], duration: 900, ease: sp }, '<')
          .add(q(root, '.l10in'), { x: [90, 74], duration: 700, ease: sp }, '<+=200').add(q(root, '.l10inl'), { x: [90, 74], duration: 700, ease: sp }, '<')
          .add(q(root, '.l10badge'), { opacity: 1, scale: 1, duration: 450, ease: 'outBack' }, '+=200')
          .add(q(root, '.l10note'), { opacity: 0, duration: 300, delay: 1400 }).add(q(root, '.l10badge'), { opacity: 0, duration: 300 }, '<')
          .add(q(root, '.l10out'), { x: 250, duration: 10 }).add(q(root, '.l10outl'), { x: 250, duration: 10 }, '<').add(q(root, '.l10in'), { x: 90, duration: 10 }, '<').add(q(root, '.l10inl'), { x: 90, duration: 10 }, '<');
        return [tl];
      },
    },
    render: {
      title: 'Rendering', where: 'this computer', dur: '1–3 min per clip', copy: 'Cutting the clips…', sub: 'crop tracked · captions burned in · audio normalised',
      svg: (data) => { const n = Math.min(data?.n || 3, 12), bw = Math.min(40, Math.floor(190 / n) - 6); let qv = ''; for (let i = 0; i < n; i++) qv += `<rect class='l11q' x='${36 + i * (bw + 6)}' y='60' width='${bw}' height='72' rx='${Math.min(6, bw / 4)}' fill='#19191d' stroke='#2c2c32'/>`; let f = ''; for (let i = 0; i < 8; i++) f += `<rect class='l11fr' x='6' y='${170 - i * 24}' width='100' height='22' fill='${['#2b2530', '#332a26', '#26303a', '#2e2a33'][i % 4]}'/>`; const w = (data?.words || ['every', 'word', 'timed']).map((t, i) => `<text class='l11w' x='${14 + i * 30}' y='160' fill='${i === 2 ? '#ffd24a' : '#fff'}' font-family='${DISP}' font-size='12' font-weight='800' style='transform-box:fill-box;transform-origin:center'>${E(t)}</text>`).join(''); let m = ''; for (let i = 0; i < 12; i++) m += `<rect class='l11mb' x='${400 + i * 10}' y='170' width='6' height='${10 + (i * 29) % 40}' rx='2' fill='${i > 8 ? '#f0a742' : '#48d597'}' style='transform-box:fill-box;transform-origin:center bottom'/>`; return `${qv}<g transform='translate(240 20)'><rect x='0' y='0' width='112' height='200' rx='10' fill='#0e0e10' stroke='#2c2c32'/><clipPath id='l11c'><rect x='6' y='6' width='100' height='188' rx='6'/></clipPath><g clip-path='url(#l11c)'>${f}</g>${w}<circle cx='56' cy='100' r='30' fill='none' stroke='#26262b' stroke-width='4'/><circle class='l11ring' cx='56' cy='100' r='30' fill='none' stroke='#ffd24a' stroke-width='4' stroke-linecap='round' stroke-dasharray='188' stroke-dashoffset='188' transform='rotate(-90 56 100)'/><text class='l11pct' x='56' y='105' text-anchor='middle' fill='#ececea' font-family='${DISP}' font-size='15' font-weight='700'>0%</text></g>${m}<text x='460' y='60' text-anchor='middle' fill='#a3a39f' font-family='${SANS}' font-size='12'>audio −14 LUFS</text>`; },
      start(root, data) {
        set('.l11fr', root, { translateY: 40, opacity: 0 }); set('.l11w', root, { opacity: 0, scale: .5 });
        const meter = A.animate(qa(root, '.l11mb'), { scaleY: [.3, 1], duration: 380, loop: true, alternate: true, delay: A.stagger(50), ease: 'inOutSine' });
        if (data?.live) { this.update(root, data); return [meter]; }
        const p = { v: 0 }, pt = q(root, '.l11pct');
        const tl = A.createTimeline({ loop: true, defaults: { ease: 'outCubic' } });
        tl.add(qa(root, '.l11fr'), { translateY: 0, opacity: 1, duration: 400, delay: A.stagger(300) })
          .add(q(root, '.l11ring'), { strokeDashoffset: 0, duration: 3000, ease: 'linear' }, 0)
          .add(p, { v: 100, duration: 3000, ease: 'linear', modifier: A.utils.round(0), onUpdate: () => { pt.textContent = p.v + '%'; } }, 0)
          .add(qa(root, '.l11w'), { opacity: 1, scale: 1, duration: 300, ease: 'outBack', delay: A.stagger(260) }, 1600)
          .add(qa(root, '.l11fr'), { opacity: 0, duration: 300, delay: 900 }).add(qa(root, '.l11w'), { opacity: 0, duration: 300 }, '<').add(q(root, '.l11ring'), { strokeDashoffset: 188, duration: 10 }, '<').add(p, { v: 0, duration: 10, onUpdate: () => { pt.textContent = '0%'; } }, '<');
        return [meter, tl];
      },
      update(root, data) {
        const k = data.clip || 1; const pct = data.pct != null ? data.pct : 0;
        qa(root, '.l11q').forEach((r, i) => { r.setAttribute('fill', i < k - 1 ? '#2c5a45' : i === k - 1 ? '#3a3a20' : '#19191d'); r.setAttribute('stroke', i < k - 1 ? '#48d597' : i === k - 1 ? '#ffd24a' : '#2c2c32'); });
        A.animate(qa(root, '.l11fr'), { translateY: 0, opacity: 1, duration: 400, delay: A.stagger(80) });
        A.animate(q(root, '.l11ring'), { strokeDashoffset: 188 - 188 * (pct / 100), duration: 600, ease: 'outCubic' }); q(root, '.l11pct').textContent = pct + '%';
        A.animate(qa(root, '.l11w'), { opacity: 1, scale: 1, duration: 300, ease: 'outBack', delay: A.stagger(200) });
      },
    },
    rollup: {
      title: 'Writing a synthesis', where: 'your agent', dur: '~30 s', copy: 'Reading across the analysed videos…', sub: 'what works · next video brief · brand consistency',
      svg: () => { let v = '', l = ''; for (let i = 0; i < 6; i++) { const x = 40 + (i % 2) * 90, y = 30 + Math.floor(i / 2) * 66; v += `<rect x='${x}' y='${y}' width='70' height='44' rx='5' fill='#26262b'/><rect x='${x + 6}' y='${y + 6}' width='18' height='8' rx='2' fill='${['#48d597', '#f0a742', '#48d597', '#ff7a7a', '#48d597', '#a3a39f'][i]}'/>`; l += `<path class='l12p' d='M${x + 70} ${y + 22} C ${x + 160} ${y + 22}, 300 120, 380 120' fill='none' stroke='#ffd24a' stroke-width='1.5' opacity='.8'/>`; } return `${v}${l}<rect x='380' y='50' width='150' height='140' rx='8' fill='#19191d' stroke='#2c2c32'/>${[[78, 118, '#d6d6d2'], [100, 100], [122, 112], [144, 80], [166, 104]].map(([y, w, c]) => `<path class='l12t' d='M396 ${y}h${w}' stroke='${c || '#6f6f75'}' stroke-width='6' stroke-linecap='round'/>`).join('')}`; },
      start(root) {
        const links = A.svg.createDrawable(qa(root, '.l12p')), text = A.svg.createDrawable(qa(root, '.l12t'));
        const tl = A.createTimeline({ loop: true, defaults: { ease: 'inOutSine' } });
        tl.add(links, { draw: ['0 0', '0 1'], duration: 900, delay: A.stagger(220) }).add(text, { draw: ['0 0', '0 1'], duration: 600, delay: A.stagger(240) }, '-=400').add(links, { draw: '1 1', duration: 500, delay: 1400 }).add(text, { draw: '1 1', duration: 400 }, '<');
        return [tl];
      },
    },
    reconnect: {
      title: 'Reconnecting', where: 'page', dur: 'until it answers', copy: 'Server away…', sub: 'this tab reconnects on its own',
      svg: () => `<path class='l13ecg' d='M40 120h110l16-40 22 80 18-60 14 20h60l16-40 22 80 18-60 14 20h150' fill='none' stroke='#ffd24a' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'/><circle class='l13dot' cx='0' cy='0' r='6' fill='#ffd24a'/><text x='280' y='200' text-anchor='middle' fill='#6f6f75' font-family='${MONO}' font-size='12'>retrying every 3 s</text>`,
      start(root) {
        const ecg = A.svg.createDrawable(q(root, '.l13ecg')); const mp = A.svg.createMotionPath(q(root, '.l13ecg'));
        return [A.animate(ecg, { draw: ['0 0', '0 1', '1 1'], duration: 2600, loop: true, ease: 'linear' }), A.animate(q(root, '.l13dot'), { translateX: mp.translateX, translateY: mp.translateY, duration: 2600, loop: true, ease: 'linear' })];
      },
    },
  };

  function markup(sc, data) {
    const d = { ...sc, ...(data || {}) };
    return `<div class="loader" data-scene="${E(data?.name)}"><div class="lh"><b>${E(d.title)}</b><span class="spacer"></span><span class="pill">${E(d.where)}</span><span class="pill">${E(d.dur)}</span></div><svg viewBox="0 0 560 240" aria-hidden="true">${sc.svg(data)}</svg><div class="lc"><b class="copy">${E(d.copy)}</b><span class="sub">${E(d.sub)}</span></div></div>`;
  }
  function mount(el, name, data) {
    if (!el) return null;
    const sc = scenes[name]; if (!sc) { el.innerHTML = ''; return null; }
    unmount(el);
    el.innerHTML = markup(sc, { ...(data || {}), name });
    const root = el.firstElementChild;
    const inst = { name, root, anims: [], done: false };
    if (!REDUCED && A) { try { inst.anims = sc.start.call(sc, root, data) || []; } catch (e) { console.warn('loader', name, e); } }
    el._loader = inst;
    if (data && sc.update && data.live) { try { sc.update.call(sc, root, data, inst); } catch (e) { /* ignore */ } }
    return inst;
  }
  function update(el, data) {
    const inst = el && el._loader; if (!inst) return;
    const sc = scenes[inst.name];
    if (data.copy) inst.root.querySelector('.copy').textContent = data.copy;
    if (data.sub) inst.root.querySelector('.sub').textContent = data.sub;
    if (!REDUCED && sc.update) { try { sc.update.call(sc, inst.root, data, inst); } catch (e) { /* ignore */ } }
  }
  function unmount(el) {
    const inst = el && el._loader; if (!inst) return;
    for (const a of inst.anims) { try { a.pause(); a.revert && a.revert(); } catch (e) { /* ignore */ } }
    el._loader = null; el.innerHTML = '';
  }
  return { mount, update, unmount, scenes };
})();
