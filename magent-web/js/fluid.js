/* mAgent — live organic fluid (Three.js)
 *
 * Two passes, both on the GPU:
 *   1. FLOW  — a small, low-resolution buffer where a domain-warped 3D simplex-noise field
 *              evolves through time (noise is warped by noise that is warped by noise,
 *              and the time axis is the third noise dimension, so the shapes actually
 *              swirl, merge and split instead of sliding around).
 *   2. PAINT — full resolution: the field goes through the dark-navy / logo-blue / white
 *              colour ramp, plus hard grain that is strongest on the colour transitions.
 *
 * Cost control: 30 fps cap, low-res flow buffer, pauses off-screen and in hidden tabs,
 * single still frame when the visitor prefers reduced motion. If WebGL is not available
 * the static texture in the CSS simply stays.
 */
(function () {
  "use strict";

  var script = document.currentScript;
  var base = script && script.src ? script.src.replace(/fluid\.js[^/]*$/, "") : "js/";

  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  var NOISE = [
    "vec3 mod289(vec3 x){return x-floor(x*(1.0/289.0))*289.0;}",
    "vec4 mod289(vec4 x){return x-floor(x*(1.0/289.0))*289.0;}",
    "vec4 permute(vec4 x){return mod289(((x*34.0)+1.0)*x);}",
    "vec4 taylorInvSqrt(vec4 r){return 1.79284291400159-0.85373472095314*r;}",
    "float snoise(vec3 v){",
    "  const vec2 C=vec2(1.0/6.0,1.0/3.0); const vec4 D=vec4(0.0,0.5,1.0,2.0);",
    "  vec3 i=floor(v+dot(v,C.yyy)); vec3 x0=v-i+dot(i,C.xxx);",
    "  vec3 g=step(x0.yzx,x0.xyz); vec3 l=1.0-g; vec3 i1=min(g.xyz,l.zxy); vec3 i2=max(g.xyz,l.zxy);",
    "  vec3 x1=x0-i1+C.xxx; vec3 x2=x0-i2+C.yyy; vec3 x3=x0-D.yyy;",
    "  i=mod289(i);",
    "  vec4 p=permute(permute(permute(i.z+vec4(0.0,i1.z,i2.z,1.0))+i.y+vec4(0.0,i1.y,i2.y,1.0))+i.x+vec4(0.0,i1.x,i2.x,1.0));",
    "  float n_=0.142857142857; vec3 ns=n_*D.wyz-D.xzx;",
    "  vec4 j=p-49.0*floor(p*ns.z*ns.z); vec4 x_=floor(j*ns.z); vec4 y_=floor(j-7.0*x_);",
    "  vec4 x=x_*ns.x+ns.yyyy; vec4 y=y_*ns.x+ns.yyyy; vec4 h=1.0-abs(x)-abs(y);",
    "  vec4 b0=vec4(x.xy,y.xy); vec4 b1=vec4(x.zw,y.zw);",
    "  vec4 s0=floor(b0)*2.0+1.0; vec4 s1=floor(b1)*2.0+1.0; vec4 sh=-step(h,vec4(0.0));",
    "  vec4 a0=b0.xzyw+s0.xzyw*sh.xxyy; vec4 a1=b1.xzyw+s1.xzyw*sh.zzww;",
    "  vec3 p0=vec3(a0.xy,h.x); vec3 p1=vec3(a0.zw,h.y); vec3 p2=vec3(a1.xy,h.z); vec3 p3=vec3(a1.zw,h.w);",
    "  vec4 norm=taylorInvSqrt(vec4(dot(p0,p0),dot(p1,p1),dot(p2,p2),dot(p3,p3)));",
    "  p0*=norm.x; p1*=norm.y; p2*=norm.z; p3*=norm.w;",
    "  vec4 m=max(0.6-vec4(dot(x0,x0),dot(x1,x1),dot(x2,x2),dot(x3,x3)),0.0); m=m*m;",
    "  return 42.0*dot(m*m,vec4(dot(p0,x0),dot(p1,x1),dot(p2,x2),dot(p3,x3)));",
    "}"
  ].join("\n");

  var VERT = "varying vec2 vUv; void main(){ vUv=uv; gl_Position=vec4(position.xy,0.0,1.0); }";

  // PASS 1 — flow field. R = main field, G = secondary "vein" field used for thin bright ridges.
  var FLOW_FRAG = [
    "precision highp float;",
    "varying vec2 vUv;",
    "uniform float uTime; uniform vec2 uAspect; uniform float uScale; uniform float uSeed; uniform float uSpeed;",
    NOISE,
    "float fbm(vec3 p){ float s=0.0; float a=0.5; for(int i=0;i<3;i++){ s+=a*snoise(p); p=p*1.9+vec3(1.7,9.2,3.3); a*=0.45; } return s; }",
    "void main(){",
    "  vec2 uv=(vUv-0.5)*uAspect*uScale+vec2(uSeed,uSeed*0.37);",
    "  float t=uTime*uSpeed;",
    "  vec3 p=vec3(uv,t);",
    "  vec2 q=vec2(fbm(p), fbm(p+vec3(5.2,1.3,3.1)));",
    "  vec2 r=vec2(fbm(vec3(uv+2.4*q+vec2(1.7,9.2), t*1.2)), fbm(vec3(uv+2.4*q+vec2(8.3,2.8), t*1.2+4.0)));",
    "  float f=fbm(vec3(uv+2.2*r, t*0.8));",
    "  float vein=1.0-abs(snoise(vec3(uv*1.2+1.8*r+7.1, t*1.1)));",
    "  gl_FragColor=vec4(f, vein, 0.0, 1.0);",
    "}"
  ].join("\n");

  // PASS 2 — colour ramp + hard grain.
  var PAINT_FRAG = [
    "precision highp float;",
    "varying vec2 vUv;",
    "uniform sampler2D uField; uniform float uTime; uniform vec3 uBase;",
    "uniform float uGamma; uniform float uGrain; uniform float uGrainSize; uniform int uMask;",
    "uint pcg(uint v){ uint st=v*747796405u+2891336453u; uint w=((st>>((st>>28u)+4u))^st)*277803737u; return (w>>22u)^w; }",
    "float hash(vec2 p, float k){ uint a=pcg(uint(p.x)+pcg(uint(p.y)+pcg(uint(k)))); return float(a)*(1.0/4294967295.0); }",
    "vec3 ramp(float t){",
    "  t=clamp(t,0.0,1.0);",
    "  vec3 c=uBase;",
    "  c=mix(c, vec3(5.0,20.0,96.0)/255.0,   smoothstep(0.30,0.46,t));",
    "  c=mix(c, vec3(8.0,44.0,190.0)/255.0,  smoothstep(0.46,0.62,t));",
    "  c=mix(c, vec3(20.0,88.0,248.0)/255.0, smoothstep(0.62,0.76,t));",
    "  c=mix(c, vec3(104.0,150.0,255.0)/255.0, smoothstep(0.76,0.88,t));",
    "  c=mix(c, vec3(228.0,236.0,255.0)/255.0, smoothstep(0.88,0.96,t));",
    "  c=mix(c, vec3(252.0,252.0,249.0)/255.0, smoothstep(0.96,1.0,t));",
    "  return c;",
    "}",
    "void main(){",
    "  vec4 s=texture2D(uField, vUv);",
    "  float t=smoothstep(-0.32,0.52,s.r);",           // spreads the field over the full tonal range = contrast
    "  t=pow(t,uGamma);",
    "  t+=0.12*smoothstep(0.90,0.99,s.g)*smoothstep(0.45,0.8,t);",   // thin, bright veins inside the lit areas
    "  t=clamp(t,0.0,1.0);",
    "  t=t*t*(3.0-2.0*t);",                              // S-curve: deeper darks, brighter lights
    "  float vy=1.0-vUv.y;",
    "  float m=1.0;",
    "  if(uMask==0){ m=0.28+0.66*smoothstep(0.1,1.0,vUv.x*0.75+vy*0.55); }",   // hero: dark top-left, bright sweep lower-right
    "  else        { m=0.55+0.5*smoothstep(0.0,1.0,vUv.x); }",                // footer
    "  t*=m;",
    "  vec2 px=floor(gl_FragCoord.xy/uGrainSize);",
    "  float tk=floor(uTime*4.0);",                      // grain re-rolls 8x per second: alive, not flickery
    "  float g=hash(px,tk)+hash(px,tk+1000.0)-1.0;",
    "  g=sign(g)*pow(abs(g),0.55);",
    "  float amp=0.05+uGrain*pow(sin(3.14159*clamp(t,0.0,1.0)),0.9);",   // strongest on the transitions: the gradient dissolves into specks
    "  vec3 c=ramp(t+g*amp);",
    "  float lg=(hash(px,tk+2000.0)+hash(px,tk+3000.0)-1.0)*0.12;",
    "  c*=1.0+lg;",
    "  gl_FragColor=vec4(c,1.0);",
    "}"
  ].join("\n");

  function loadThree(cb) {
    if (window.THREE) return cb();
    var s = document.createElement("script");
    s.src = base + "vendor/three.min.js";
    s.async = true;
    s.onload = cb;
    s.onerror = function () { /* keep the static texture */ };
    document.head.appendChild(s);
  }

  function Fluid(host, opts) {
    var self = this;
    this.host = host;
    this.opts = opts;
    this.visible = true;
    this.running = false;
    this.last = 0;
    this.t0 = performance.now();

    var canvas = document.createElement("canvas");
    canvas.className = "fluid-canvas";
    canvas.setAttribute("aria-hidden", "true");
    try {
      this.renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: false, alpha: false, powerPreference: "low-power" });
    } catch (e) { return; }
    if (!this.renderer.capabilities.isWebGL2) return;      // the grain hash needs GLSL 3; otherwise keep the static texture

    this.canvas = canvas;
    this.renderer.setClearColor(0x000000, 1);

    this.camera = new THREE.Camera();
    this.quad = new THREE.PlaneGeometry(2, 2);

    this.rt = new THREE.WebGLRenderTarget(64, 64, {
      type: THREE.HalfFloatType,
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      depthBuffer: false
    });

    this.flowMat = new THREE.ShaderMaterial({
      vertexShader: VERT, fragmentShader: FLOW_FRAG,
      uniforms: {
        uTime: { value: 0 }, uAspect: { value: new THREE.Vector2(1, 1) },
        uScale: { value: opts.scale }, uSeed: { value: opts.seed }, uSpeed: { value: opts.speed }
      }
    });
    this.paintMat = new THREE.ShaderMaterial({
      vertexShader: VERT, fragmentShader: PAINT_FRAG,
      uniforms: {
        uField: { value: this.rt.texture }, uTime: { value: 0 },
        uBase: { value: new THREE.Vector3(opts.base[0] / 255, opts.base[1] / 255, opts.base[2] / 255) },
        uGamma: { value: opts.gamma }, uGrain: { value: opts.grain }, uGrainSize: { value: 1 }, uMask: { value: opts.mask }
      }
    });
    this.flowScene = new THREE.Scene(); this.flowScene.add(new THREE.Mesh(this.quad, this.flowMat));
    this.paintScene = new THREE.Scene(); this.paintScene.add(new THREE.Mesh(this.quad, this.paintMat));

    host.insertBefore(canvas, host.firstChild);

    canvas.addEventListener("webglcontextlost", function (e) {
      e.preventDefault(); self.stop(); host.classList.remove("is-live");
    });

    this.resize();
    if ("ResizeObserver" in window) new ResizeObserver(function () { self.resize(); self.draw(); }).observe(host);
    else window.addEventListener("resize", function () { self.resize(); self.draw(); });

    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        self.visible = entries[0].isIntersecting;
        self.update();
      }).observe(host);
    }
    document.addEventListener("visibilitychange", function () { self.update(); });

    this.draw();
    host.classList.add("is-live");
    this.update();
  }

  Fluid.prototype.resize = function () {
    var w = Math.max(2, this.host.clientWidth), h = Math.max(2, this.host.clientHeight);
    var dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    this.renderer.setPixelRatio(dpr);
    this.renderer.setSize(w, h, false);
    var m = Math.max(w, h);
    this.flowMat.uniforms.uAspect.value.set(w / m, h / m);
    this.paintMat.uniforms.uGrainSize.value = dpr;      // grain = 1 CSS pixel
    var fw = Math.max(48, Math.round(w * 0.4)), fh = Math.max(24, Math.round(h * 0.4));
    this.rt.setSize(fw, fh);
  };

  Fluid.prototype.time = function () {
    return reduceMotion ? this.opts.still : this.opts.start + (performance.now() - this.t0) / 1000;
  };

  Fluid.prototype.draw = function () {
    var t = this.time();
    this.flowMat.uniforms.uTime.value = t;
    this.paintMat.uniforms.uTime.value = t;
    this.renderer.setRenderTarget(this.rt);
    this.renderer.render(this.flowScene, this.camera);
    this.renderer.setRenderTarget(null);
    this.renderer.render(this.paintScene, this.camera);
  };

  Fluid.prototype.update = function () {
    var shouldRun = this.visible && !document.hidden && !reduceMotion;
    if (shouldRun && !this.running) { this.running = true; this.loop(performance.now()); }
    else if (!shouldRun) this.running = false;
  };
  Fluid.prototype.stop = function () { this.running = false; };

  Fluid.prototype.loop = function (now) {
    var self = this;
    if (!this.running) return;
    requestAnimationFrame(function (n) { self.loop(n); });
    if (now - this.last < 33) return;      // ~30 fps
    this.last = now;
    this.draw();
  };

  function boot() {
    var hero = document.querySelector(".hero .stage .horizon");
    var desktop = document.querySelector(".stage--desktop .horizon");
    var foot = document.querySelector(".foot");
    var fluidHero = { seed: 3.0, scale: 0.55, speed: 0.004, start: 20, still: 60, gamma: 1.6, grain: 0.34, base: [13, 12, 11], mask: 0 };
    if (hero) new Fluid(hero, fluidHero);
    if (desktop) new Fluid(desktop, Object.assign({}, fluidHero, { seed: 8.0, start: 44, still: 88 }));
    if (foot) new Fluid(foot, { seed: 11.0, scale: 0.6, speed: 0.0035, start: 60, still: 150, gamma: 1.6, grain: 0.34, base: [0, 0, 0], mask: 1 });
  }

  function start() { loadThree(boot); }

  if (document.readyState === "complete") schedule(); else window.addEventListener("load", schedule);
  function schedule() {
    if ("requestIdleCallback" in window) requestIdleCallback(start, { timeout: 1500 });
    else setTimeout(start, 200);
  }
})();
