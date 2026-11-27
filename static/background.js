// Floating lime specks on a fixed canvas behind the app. Also keeps the page in
// dark mode, since the colours in style.css are made for dark. app.py loads this
// into the page <head>.
(() => {
  const SPECKS = 28;
  const COLORS = ['#d4ff3a', '#bef264'];

  const start = () => {
    // Gradio sets the "dark" class from the system setting; keep it on.
    const lockDark = () => document.body.classList.add('dark');
    lockDark();
    new MutationObserver(lockDark).observe(document.body, { attributes: true, attributeFilter: ['class'] });

    const canvas = document.createElement('canvas');
    canvas.id = 'bg-canvas';
    document.body.prepend(canvas);
    const ctx = canvas.getContext('2d');
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const rand = (a, b) => a + Math.random() * (b - a);
    let W = 0, H = 0;

    const resize = () => {
      const dpr = window.devicePixelRatio || 1;
      W = innerWidth; H = innerHeight;
      canvas.width = W * dpr; canvas.height = H * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    addEventListener('resize', resize);

    const specks = Array.from({ length: SPECKS }, () => ({
      x: rand(0, W), y: rand(0, H), r: rand(1.4, 3.6),
      vx: rand(-0.3, 0.3), vy: rand(-0.3, 0.3),
      color: COLORS[Math.floor(Math.random() * COLORS.length)],
      alpha: rand(0.3, 0.8), phase: rand(0, Math.PI * 2),
    }));

    const draw = (t) => {
      ctx.clearRect(0, 0, W, H);
      for (const s of specks) {
        if (!still) {
          s.x += s.vx;
          s.y += s.vy;
          // Wrap around the screen edges.
          if (s.x < -20) s.x = W + 20; else if (s.x > W + 20) s.x = -20;
          if (s.y < -20) s.y = H + 20; else if (s.y > H + 20) s.y = -20;
        }
        ctx.globalAlpha = s.alpha * (0.55 + 0.45 * Math.sin(t / 900 + s.phase * 3)); // twinkle
        ctx.fillStyle = ctx.shadowColor = s.color;
        ctx.shadowBlur = s.r * 6;
        ctx.beginPath();
        ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
        ctx.fill();
      }
      if (!still) requestAnimationFrame(draw);
    };
    requestAnimationFrame(draw);
  };

  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', start);
  else start();
})();
