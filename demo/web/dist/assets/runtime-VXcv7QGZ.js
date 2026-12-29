import{a as e,i as t,n,r,t as i}from"./index-Bjtvx9jS.js";var a=1e3,o=2.27,s=new Float32Array([-1,1,0,1,-1,-1,0,0,1,1,1,1,-1,-1,0,0,1,-1,1,0,1,1,1,1]),c=`#version 300 es
in vec2 aPos;
in vec2 aUv;
out vec2 vUv;
void main() {
  vUv = aUv;
  gl_Position = vec4(aPos, 0.0, 1.0);
}
`,l=`#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;

layout( std140 ) uniform Lens {
  vec2 uSize;
  float uUnit;
  vec2 uCenter;
  vec2 uStretch;
  vec2 uHalf;
  float uRadius;
  float uBevel;
  float uRefract;
  vec2 uShift;
  float uMag;
  float uDisp;
  float uBlurC;
  float uBlurE;
  float uBlurShift;
  vec3 uSurface;
  float uTopRefl;
  vec3 uFrostCenter;
  vec3 uFrostEdge;
  float uFrost;
  float uInner;
  vec2 uLightDir;
  float uLightMix;
  float uDevicePx;
  float uRim;
  float uCaustic;
  vec4 uLight;
  float uLensOn;
  float uFgHide;
  float uShSoft;
  float uShOff;
  float uShOp;
};
uniform sampler2D uBack;
uniform sampler2D uFront;

in vec2 vUv;
out vec4 outColor;

vec2 px;
vec2 p;
vec2 st;
vec2 stBack;
vec4 baseTexel;
vec4 base;
vec2 local;
vec2 q;
float dist;
vec2 qH;
float h;
vec2 qHx;
vec2 qHy;
vec3 normal;
float depth;
float edge;
vec2 qDx;
vec2 qDy;
vec2 sdfSlope;
vec2 sdfDir;
vec2 refr;
vec2 origin;
vec2 magnified;
vec2 atG;
vec2 uvG;
float disp;
vec2 atR;
vec2 uvR;
vec2 stR;
float lod;
vec4 texelR;
vec2 uvGreen;
vec2 stG;
vec4 texelG;
vec2 atB;
vec2 uvB;
vec2 stB;
vec4 texelB;
vec3 glass;
float nx;
float up;
float left;
float right;
float down;
float lightCos;
float facing;
vec3 rimCol;
float away;
float lean;
float rimW;
float aa;
float mask;
vec2 stFg;
vec2 stFront;
vec4 fgTexel;
vec4 fg;
vec2 qNear;
vec2 qFar;
float keep;
vec4 col;

void main() {
  px = ( vec2( vUv.x, ( 1.0 - vUv.y ) ) * uSize );
  p = ( px / vec2( uUnit ) );
  st = vec2( vUv.x, vUv.y );
  stBack = st;
  baseTexel = texture( uBack, stBack );
  base = baseTexel;

  local = ( ( p - uCenter ) / uStretch );
  q = ( ( abs( local ) - uHalf ) + vec2( uRadius ) );
  dist = ( ( length( max( q, 0.0 ) ) + min( max( q.x, q.y ), 0.0 ) ) - uRadius );

  qH = ( ( abs( local ) - uHalf ) + vec2( uRadius ) );
  h = sqrt( ( 1.0 - pow( ( 1.0 - pow( clamp( ( ( - ( ( length( max( qH, 0.0 ) ) + min( max( qH.x, qH.y ), 0.0 ) ) - uRadius ) ) / uBevel ), 0.0, 1.0 ), 0.7142857142857143 ) ), 2.0 ) ) );
  qHx = ( ( abs( ( local + vec2( 1.25, 0.0 ) ) ) - uHalf ) + vec2( uRadius ) );
  qHy = ( ( abs( ( local + vec2( 0.0, 1.25 ) ) ) - uHalf ) + vec2( uRadius ) );
  normal = normalize( vec3( ( - ( ( vec2( ( sqrt( ( 1.0 - pow( ( 1.0 - pow( clamp( ( ( - ( ( length( max( qHx, 0.0 ) ) + min( max( qHx.x, qHx.y ), 0.0 ) ) - uRadius ) ) / uBevel ), 0.0, 1.0 ), 0.7142857142857143 ) ), 2.0 ) ) ) - h ), ( sqrt( ( 1.0 - pow( ( 1.0 - pow( clamp( ( ( - ( ( length( max( qHy, 0.0 ) ) + min( max( qHy.x, qHy.y ), 0.0 ) ) - uRadius ) ) / uBevel ), 0.0, 1.0 ), 0.7142857142857143 ) ), 2.0 ) ) ) - h ) ) / vec2( 1.25 ) ) * vec2( 42.0 ) ) ), 1.0 ) );
  depth = clamp( ( 1.0 - h ), 0.0, 1.0 );
  edge = smoothstep( ( uBevel * 0.35 ), 0.0, ( - dist ) );
  qDx = ( ( abs( ( local + vec2( 1.25, 0.0 ) ) ) - uHalf ) + vec2( uRadius ) );
  qDy = ( ( abs( ( local + vec2( 0.0, 1.25 ) ) ) - uHalf ) + vec2( uRadius ) );
  sdfSlope = vec2( ( ( ( length( max( qDx, 0.0 ) ) + min( max( qDx.x, qDx.y ), 0.0 ) ) - uRadius ) - dist ), ( ( ( length( max( qDy, 0.0 ) ) + min( max( qDy.x, qDy.y ), 0.0 ) ) - uRadius ) - dist ) );
  sdfDir = ( dot( sdfSlope, sdfSlope ) > 0.0 ) ? normalize( sdfSlope ) : vec2( 0.0 );

  refr = ( - ( ( sdfDir * vec2( uRefract ) ) * vec2( pow( edge, 1.6 ) ) ) );
  origin = ( uCenter + uShift );
  magnified = ( local * vec2( ( 1.0 / ( ( uMag * h ) + 1.0 ) ) ) );
  atG = ( ( ( origin + magnified ) + refr ) * vec2( uUnit ) );
  uvG = clamp( vec2( ( atG.x / uSize.x ), ( 1.0 - ( atG.y / uSize.y ) ) ), vec2( 0.0005, 0.0005 ), vec2( 0.9995, 0.9995 ) );
  disp = ( uDisp * 0.35 );
  atR = ( ( ( origin + magnified ) + ( refr * vec2( ( disp + 1.0 ) ) ) ) * vec2( uUnit ) );
  uvR = clamp( vec2( ( atR.x / uSize.x ), ( 1.0 - ( atR.y / uSize.y ) ) ), vec2( 0.0005, 0.0005 ), vec2( 0.9995, 0.9995 ) );
  stR = uvR;
  lod = max( ( mix( uBlurC, uBlurE, pow( edge, 1.3 ) ) + uBlurShift ), 0.0 );
  texelR = textureLod( uBack, stR, lod );
  uvGreen = uvG;
  stG = uvGreen;
  texelG = textureLod( uBack, stG, lod );
  atB = ( ( ( origin + magnified ) + ( refr * vec2( ( 1.0 - disp ) ) ) ) * vec2( uUnit ) );
  uvB = clamp( vec2( ( atB.x / uSize.x ), ( 1.0 - ( atB.y / uSize.y ) ) ), vec2( 0.0005, 0.0005 ), vec2( 0.9995, 0.9995 ) );
  stB = uvB;
  texelB = textureLod( uBack, stB, lod );
  glass = vec3( ( texelR.xyz + ( vec3( ( 1.0 - texelR.w ) ) * uSurface ) ).x, ( texelG.xyz + ( vec3( ( 1.0 - texelG.w ) ) * uSurface ) ).y, ( texelB.xyz + ( vec3( ( 1.0 - texelB.w ) ) * uSurface ) ).z );

  nx = ( local.x / uHalf.x );
  glass = ( glass * pow( clamp( ( vec3( 1.0 ) - ( vec3( 1.0, 1.0, 0.72 ) * vec3( ( ( ( ( smoothstep( 0.75, -0.05, ( local.y / uHalf.y ) ) * ( ( nx * -0.12 ) + 1.0 ) ) * uTopRefl ) * 0.6 ) + 0.02 ) ) ) ), vec3( 0.0 ), vec3( 1.0 ) ), vec3( 0.45454545454545453 ) ) );

  glass = mix( glass, mix( uFrostCenter, uFrostEdge, pow( depth, 1.6 ) ), uFrost );

  up = clamp( ( - sdfDir.y ), 0.0, 1.0 );
  left = clamp( ( - sdfDir.x ), 0.0, 1.0 );
  right = clamp( sdfDir.x, 0.0, 1.0 );
  down = clamp( sdfDir.y, 0.0, 1.0 );
  glass = ( glass * vec3( pow( clamp( ( 1.0 - ( ( ( smoothstep( ( uBevel * -0.19 ), ( uBevel * -0.024 ), dist ) * ( ( ( up + ( left * 0.6 ) ) + ( right * 0.3 ) ) + ( down * 0.15 ) ) ) * uInner ) * 2.2 ) ), 0.0, 1.0 ), 0.45454545454545453 ) ) );
  glass = ( glass * vec3( pow( clamp( ( 1.0 - ( ( ( smoothstep( ( uBevel * -0.73 ), ( uBevel * -0.13 ), dist ) * left ) * uInner ) * 2.0 ) ), 0.0, 1.0 ), 0.45454545454545453 ) ) );
  glass = ( glass * vec3( pow( clamp( ( 1.0 - ( ( ( exp( ( - pow( abs( ( ( dist + ( uBevel * 0.45 ) ) / ( uBevel * 0.26 ) ) ), 2.0 ) ) ) * ( ( ( ( right * 0.9 ) + ( up * 0.5 ) ) + ( left * 0.4 ) ) + ( down * 0.3 ) ) ) * uInner ) * 1.5 ) ), 0.0, 1.0 ), 0.45454545454545453 ) ) );

  lightCos = dot( sdfDir, uLightDir );
  facing = clamp( lightCos, 0.0, 1.0 );
  rimCol = mix( vec3( 1.0, 1.0, 1.0 ), mix( vec3( 0.82, 0.9, 1.08 ), vec3( 1.2, 0.95, 0.78 ), smoothstep( 0.1, -0.5, nx ) ), ( down * 0.6 ) );
  away = clamp( ( - lightCos ), 0.0, 1.0 );
  lean = ( uLightMix * 0.4 );
  rimCol = mix( rimCol, vec3( 0.12, 0.6, 1.2 ), ( mix( left, away, lean ) * 0.85 ) );
  rimW = max( ( uDevicePx * 1.1 ), 1.0 );
  glass = ( glass + ( rimCol * vec3( ( ( ( smoothstep( ( rimW * 1.6 ), 0.0, abs( ( dist + ( rimW * 1.8 ) ) ) ) * mix( ( ( ( ( pow( right, 2.0 ) * exp( ( - pow( abs( ( local.y / 30.0 ) ), 2.0 ) ) ) ) * 0.9 ) + ( pow( down, 2.0 ) * 0.2 ) ) + ( pow( left, 2.0 ) * 0.55 ) ), ( ( pow( facing, 2.0 ) * 0.9 ) + ( pow( away, 2.0 ) * 0.55 ) ), lean ) ) * uRim ) + ( ( pow( clamp( ( 1.0 - normal.z ), 0.0, 1.0 ), 6.0 ) * mix( right, facing, lean ) ) * 0.02 ) ) ) ) );

  glass = ( glass + ( vec3( 1.0, 0.92, 0.86 ) * vec3( ( ( smoothstep( 0.72, 0.98, depth ) * down ) * uCaustic ) ) ) );

  glass = mix( glass, vec3( 1.0, 1.0, 1.0 ), ( uLight.w * max( ( 1.0 - ( length( ( ( p - uCenter ) - uLight.xy ) ) / max( uLight.z, 0.001 ) ) ), 0.0 ) ) );

  aa = max( fwidth( dist ), 0.0001 );
  mask = ( smoothstep( aa, ( - aa ), dist ) * uLensOn );

  stFg = vec2( vUv.x, vUv.y );
  stFront = stFg;
  fgTexel = texture( uFront, stFront );
  fg = ( fgTexel * vec4( ( 1.0 - ( ( mask * ( 1.0 - uFrost ) ) * uFgHide ) ) ) );

  qNear = ( ( abs( ( local - vec2( 0.0, uShOff ) ) ) - uHalf ) + vec2( uRadius ) );
  qFar = ( ( abs( ( local - vec2( 0.0, ( uShOff * 1.6 ) ) ) ) - uHalf ) + vec2( uRadius ) );
  keep = pow( clamp( ( 1.0 - ( ( clamp( ( ( ( ( ( 1.0 - smoothstep( -6.0, uShSoft, ( ( length( max( qNear, 0.0 ) ) + min( max( qNear.x, qNear.y ), 0.0 ) ) - uRadius ) ) ) * uShOp ) + ( ( 1.0 - smoothstep( -10.0, ( uShSoft * 1.5 ), ( ( length( max( qFar, 0.0 ) ) + min( max( qFar.x, qFar.y ), 0.0 ) ) - uRadius ) ) ) * uShOp ) ) * ( ( smoothstep( -0.1, 0.9, ( local.y / uHalf.y ) ) * 0.92 ) + 0.08 ) ) * smoothstep( -4.0, 14.0, dist ) ), 0.0, 0.85 ) * smoothstep( 0.0, 14.0, min( min( px.x, px.y ), min( ( uSize.x - px.x ), ( uSize.y - px.y ) ) ) ) ) * uLensOn ) ), 0.0, 1.0 ), 0.45454545454545453 );

  col = ( fg + ( mix( vec4( ( base.xyz * vec3( keep ) ), ( base.w + ( ( 1.0 - base.w ) * ( 1.0 - keep ) ) ) ), vec4( clamp( glass, vec3( 0.0 ), vec3( 1.0 ) ), 1.0 ), mask ) * vec4( ( 1.0 - fg.w ) ) ) );
  outColor = max( vec4( col.xyz, col.w ), 0.0 );
}
`,u=`uSize.uUnit.uCenter.uStretch.uHalf.uRadius.uBevel.uRefract.uShift.uMag.uDisp.uBlurC.uBlurE.uBlurShift.uSurface.uTopRefl.uFrostCenter.uFrostEdge.uFrost.uInner.uLightDir.uLightMix.uDevicePx.uRim.uCaustic.uLight.uLensOn.uFgHide.uShSoft.uShOff.uShOp`.split(`.`),d=/^(#[\da-f]+|rgba?\([\d\s.,/%]+\))$/i,f=(e,t)=>[Math.min(e[0],t[0]),Math.min(e[1],t[1]),Math.max(e[2],t[2]),Math.max(e[3],t[3])],p=([e,t,n,r])=>(n-e)*(r-t);function m(){let e=document.createElement(`canvas`);return e.width=2,e.height=2,e}function h(e){let t=e.closest(`[data-theme]`)?.getAttribute(`data-theme`);return t?t===`dark`?`dark`:`light`:document.documentElement.classList.contains(`dark`)?`dark`:`light`}function g(e,t){let[r,i,a]=n(t);e[0]=r,e[1]=i,e[2]=a}var _=()=>Math.min(window.devicePixelRatio||1,2);async function v(n){let v=document.createElement(`canvas`),y=Math.round((n?.width??1)*_()),b=Math.round((n?.height??1)*_());v.width=Math.max(y,256),v.height=y>256?b:Math.max(b,256);let x=v.getContext(`webgl2`,{alpha:!0,premultipliedAlpha:!0,antialias:!1,depth:!1,stencil:!1});if(!x)throw Error(`WebGL2 is not available`);let S=x,C=0,w,T=0,E=0,D,O,k=!1,A,j=new Float32Array,M=!1;function N(){S.getExtension(`KHR_parallel_shader_compile`);let e=(e,t)=>{let n=S.createShader(e);return S.shaderSource(n,t),S.compileShader(n),n};O=[e(S.VERTEX_SHADER,c),e(S.FRAGMENT_SHADER,l)],D=S.createProgram();for(let e of O)S.attachShader(D,e);S.bindAttribLocation(D,0,`aPos`),S.bindAttribLocation(D,1,`aUv`),S.linkProgram(D),S.flush(),k=!1,S.bindBuffer(S.ARRAY_BUFFER,S.createBuffer()),S.bufferData(S.ARRAY_BUFFER,s,S.STATIC_DRAW),S.enableVertexAttribArray(0),S.vertexAttribPointer(0,2,S.FLOAT,!1,16,0),S.enableVertexAttribArray(1),S.vertexAttribPointer(1,2,S.FLOAT,!1,16,8),S.disable(S.BLEND),S.disable(S.DEPTH_TEST),S.enable(S.SCISSOR_TEST),S.pixelStorei(S.UNPACK_FLIP_Y_WEBGL,!0),S.pixelStorei(S.UNPACK_PREMULTIPLY_ALPHA_WEBGL,!0),S.pixelStorei(S.UNPACK_COLORSPACE_CONVERSION_WEBGL,S.NONE),S.activeTexture(S.TEXTURE1),S.bindTexture(S.TEXTURE_2D,S.createTexture()),S.texParameteri(S.TEXTURE_2D,S.TEXTURE_MIN_FILTER,S.LINEAR),S.texImage2D(S.TEXTURE_2D,0,S.RGBA8,1,1,0,S.RGBA,S.UNSIGNED_BYTE,new Uint8Array(4)),S.activeTexture(S.TEXTURE0),w=S.createFramebuffer(),S.bindFramebuffer(S.FRAMEBUFFER,w);let t=S.createRenderbuffer();S.bindRenderbuffer(S.RENDERBUFFER,t),S.framebufferRenderbuffer(S.FRAMEBUFFER,S.COLOR_ATTACHMENT0,S.RENDERBUFFER,t),S.bindFramebuffer(S.FRAMEBUFFER,null),T=E=0}N(),M=!0;function P(){if(k)return!0;if(!S.getProgramParameter(D,S.LINK_STATUS)){if(S.isContextLost())return!1;for(let e of O)S.getShaderParameter(e,S.COMPILE_STATUS)||console.warn(`[liquid-glass] control shader failed to compile`,S.getShaderInfoLog(e));return console.warn(`Liquid glass renderer unavailable: the glass shader did not link`),M=!1,H(!0),!1}k=!0,S.useProgram(D);let e=S.getUniformBlockIndex(D,`Lens`);S.uniformBlockBinding(D,e,0);let t=S.getActiveUniforms(D,S.getUniformIndices(D,[...u]),S.UNIFORM_OFFSET);return A=Object.fromEntries(u.map((e,n)=>[e,t[n]/4])),j=new Float32Array(S.getActiveUniformBlockParameter(D,e,S.UNIFORM_BLOCK_DATA_SIZE)/4),S.bindBufferBase(S.UNIFORM_BUFFER,0,S.createBuffer()),S.bufferData(S.UNIFORM_BUFFER,j.byteLength,S.DYNAMIC_DRAW),S.uniform1i(S.getUniformLocation(D,`uBack`),0),S.uniform1i(S.getUniformLocation(D,`uFront`),1),!0}function F(e,t){return e?S.bindTexture(S.TEXTURE_2D,e):(e=S.createTexture(),S.bindTexture(S.TEXTURE_2D,e),S.texParameteri(S.TEXTURE_2D,S.TEXTURE_WRAP_S,S.CLAMP_TO_EDGE),S.texParameteri(S.TEXTURE_2D,S.TEXTURE_WRAP_T,S.CLAMP_TO_EDGE),S.texParameteri(S.TEXTURE_2D,S.TEXTURE_MAG_FILTER,S.LINEAR),S.texParameteri(S.TEXTURE_2D,S.TEXTURE_MIN_FILTER,S.LINEAR_MIPMAP_LINEAR)),S.texImage2D(S.TEXTURE_2D,0,S.RGBA8,S.RGBA,S.UNSIGNED_BYTE,t),S.generateMipmap(S.TEXTURE_2D),e}function ee(e,t,n,r,i){if(!Number.isFinite(t+n+r+i))return[0,0,e.devW,e.devH];let a=t=>Math.min(Math.max(t,0),e.devW),o=t=>Math.min(Math.max(t,0),e.devH);return[a(Math.floor(t)-3),o(Math.floor(n)-3),a(Math.ceil(r)+3),o(Math.ceil(i)+3)]}function te(e){let t=e.bgCanvas.getContext(`2d`);return t.setTransform(1,0,0,1,0,0),t.clearRect(0,0,e.devW,e.devH),t.setTransform(e.dpr,0,0,e.dpr,0,0),t}let I=new Set,L=window.matchMedia(`(prefers-reduced-motion: reduce)`),R=0,z=()=>{R||=requestAnimationFrame(ae)},B=!1,V=0,H=e=>{if(clearTimeout(V),B!==e){B=e;for(let e of I)e.onGone(B)}};v.addEventListener(`webglcontextlost`,e=>{e.preventDefault(),M=!1,clearTimeout(V),V=window.setTimeout(()=>H(!0),a)}),v.addEventListener(`webglcontextrestored`,()=>{for(let e of I)e.bgTex=e.painted=e.sent=null,e.dirty=!0;N(),(M=P())&&H(!1),z()});let U=new IntersectionObserver(e=>{for(let t of e)for(let e of I)e.canvas===t.target&&(e.visible=t.isIntersecting,e.visible&&(e.dirty=!0));z()}),W=()=>{I.forEach(e=>e.dirty=!0),z()};new MutationObserver(W).observe(document.documentElement,{attributes:!0,attributeFilter:[`data-theme`],subtree:!0}),new MutationObserver(W).observe(document.documentElement,{attributes:!0,attributeFilter:[`class`]});function G(e,t){let n=_(),r=Math.max(2,Math.round(t.width*n)),i=Math.max(2,Math.round(t.height*n));(r!==e.devW||i!==e.devH||n!==e.dpr)&&(e.devW=r,e.devH=i,e.dpr=n,e.canvas.width=r,e.canvas.height=i,e.bgCanvas.width=r,e.bgCanvas.height=i,e.painted=e.sent=null)}let K={x:0,y:0,active:!1,moved:!1,mix:0};window.addEventListener(`pointermove`,e=>{K.x=e.clientX,K.y=e.clientY,K.active=!0,K.moved=!0,z()},{passive:!0}),window.addEventListener(`scroll`,()=>{K.moved=!0,z()},{passive:!0,capture:!0}),document.documentElement.addEventListener(`pointerleave`,()=>{K.active=!1,K.moved=!0,z()});for(let e of[`pointerdown`,`pointerup`,`pointercancel`,`pointerout`])window.addEventListener(e,z,{passive:!0,capture:!0});let q={x:0,y:0,over:null,id:-1};window.addEventListener(`pointermove`,e=>{t.on&&e.pointerId===q.id&&(q.x=e.clientX,q.y=e.clientY,q.over=e.target)},{passive:!0,capture:!0}),window.addEventListener(`pointerdown`,e=>{t.on&&e.button===0&&!r.has(e)&&(q.x=e.clientX,q.y=e.clientY,q.over=e.target,q.id=e.pointerId)},{passive:!0,capture:!0});let J=e=>{if(e.pointerId===q.id){q.id=-1;for(let e of I)e.light.press=!1}};window.addEventListener(`pointerup`,J,{passive:!0,capture:!0}),window.addEventListener(`pointercancel`,J,{passive:!0,capture:!0});let Y=e=>{if(e.key!==` `&&e.key!==`Enter`)return;let n=e.type===`keydown`;if(n&&(!t.on||e.repeat))return;let r=document.activeElement;for(let e of I){let t=e.canvas.parentElement,i=n&&!!r&&!!t&&(t.contains(r)||r.contains(t));i&&!e.light.key&&!e.light.press&&(e.light.x=e.light.y=0),e.light.key=i}z()};window.addEventListener(`keydown`,Y,!0),window.addEventListener(`keyup`,Y,!0),window.addEventListener(`focusout`,()=>{for(let e of I)e.light.key=!1;z()},!0);function ne(n,r,i,a){let o=n.light,s=n.u.light;if(!t.on&&o.glow.x===0&&s[3]===0)return{changed:!1,moving:!1};if(t.on&&n.lensHx>0&&q.id!==-1&&!o.press){let e=n.canvas.getBoundingClientRect(),t=e.left+n.lensX*r.unit,i=e.top+n.lensY*r.unit,a=n.canvas.parentElement;Math.abs(q.x-t)<=n.lensHx*r.unit&&Math.abs(q.y-i)<=n.lensHy*r.unit&&a&&q.over instanceof Node&&a.contains(q.over)&&!a.matches(`:disabled, [data-disabled], [aria-disabled="true"]`)&&(o.press=!0,o.x=q.x-t,o.y=q.y-i)}let c=o.press||o.key,l=t.on&&c?t.press:0,u=!1;a?(o.glow.x=l,o.glow.v=0):u=e(o.glow,l,c?{omega:2*Math.PI/Math.max(t.rise,.01),zeta:Math.min(1,Math.max(.05,1-t.riseBounce))}:{omega:2*Math.PI/Math.max(t.fade,.01),zeta:1},i);let d=Math.min(1,Math.max(0,o.glow.x)),f=h(n.canvas)===`dark`?t.strengthDark:t.strength,p=Math.min(Math.max(t.sizeMin,t.sizeMax),Math.max(t.sizeMin,t.size*2*Math.max(n.lensHx,n.lensHy)*r.unit)),m=d>0?[o.x/r.unit,o.y/r.unit,p/r.unit,d*Math.min(1,Math.max(0,f))]:[0,0,1,0],g=m[0]!==s[0]||m[1]!==s[1]||m[2]!==s[2]||m[3]!==s[3];if(g)for(let e=0;e<4;e++)s[e]=m[e];return{changed:g,moving:u}}function X(e,t){let n=e.canvas.getBoundingClientRect(),r=K.x-(n.left+e.lensX*t.unit),i=K.y-(n.top+e.lensY*t.unit),a=Math.hypot(r,i)>.5?Math.round(360/Math.PI*Math.atan2(i,r)):e.aim,o=t.cursorLight?K.mix:0,s=o===e.u.lightMix&&(o===0||a===e.aim);return a!==e.aim&&(e.aim=a,e.u.lightDir[0]=Math.cos(a*Math.PI/360),e.u.lightDir[1]=Math.sin(a*Math.PI/360)),e.u.lightMix=o,!s}let Z=[];function Q(e){if(!M||!e.bgTex||!P())return;C=Math.max(C,e.devH),v.width<e.devW&&(v.width=e.devW),v.height<C&&(v.height=C);let t=e.u;j.set(t.size,A.uSize),j[A.uUnit]=t.unit,j[A.uDevicePx]=t.devicePx,j[A.uBlurShift]=t.blurShift,j.set(t.center,A.uCenter),j.set(t.half,A.uHalf),j[A.uRadius]=t.radius,j[A.uBevel]=t.bevel,j[A.uRefract]=t.refract,j[A.uMag]=t.mag,j[A.uDisp]=t.disp,j[A.uBlurC]=t.blurC,j[A.uBlurE]=t.blurE,j[A.uFrost]=t.frost,j[A.uRim]=t.rim,j[A.uCaustic]=t.caustic,j[A.uInner]=t.inner,j[A.uTopRefl]=t.topRefl,j[A.uShOp]=t.shOp,j[A.uShSoft]=t.shSoft,j[A.uShOff]=t.shOff,j.set(t.stretch,A.uStretch),j.set(t.shift,A.uShift),j.set(t.frostCenter,A.uFrostCenter),j.set(t.frostEdge,A.uFrostEdge),j.set(t.surface,A.uSurface),j[A.uLensOn]=t.lensOn,j.set(t.lightDir,A.uLightDir),j[A.uLightMix]=t.lightMix,j.set(t.light,A.uLight);let n=C-e.devH,r=new Uint32Array(j.buffer),i=n===e.low?e.sent:null;if(!e.fresh&&i?.every((e,t)=>e===r[t]))return;let a=function(e){let{center:t,half:n,stretch:r,unit:i,shOp:a,shSoft:o,shOff:s}=e.u;if(!j.every(Number.isFinite)||a!==0&&!(o>0))return[0,0,e.devW,e.devH];let c=e=>a===0?0:Math.max(0,o+e*s,1.5*o+e*1.6*s),l=(n[0]+c(0))*r[0];return ee(e,(t[0]-l)*i,(t[1]-(n[1]+c(-1))*r[1])*i,(t[0]+l)*i,(t[1]+(n[1]+c(1))*r[1])*i)}(e),o=[0,0,e.devW,e.devH],s=[o];if(i){let t=f(e.lens,a),n=f(t,e.fresh??t),r=e.fresh&&p(n)>p(t)+p(e.fresh)?[t,e.fresh]:[n];r.reduce((e,t)=>e+p(t),0)<p(o)/2&&(s=r)}e.sent=r.slice(),e.low=n,e.lens=a,e.fresh=null,e.parts=s,Z.push(e)}let re=null;function ie(e,t){let n=e.spec();G(e,n);let r=h(e.canvas),a=i[r],s=!0,c=e.direct?te(e):e.bgCanvas.getContext(`2d`),l=n.draw(c,re??=m().getContext(`2d`),a,r,(t,n)=>{s=!1,function(e,t,n){if(!M)return;let r=[t,...Object.values(n)],i=e.painted;if(i&&r.every((e,t)=>Object.is(e,i[t])&&(typeof e!=`string`||d.test(e))))return;e.painted=r;let[a,o,s,c]=t(te(e),n);e.bgTex=F(e.bgTex,e.bgCanvas);let l=ee(e,a*e.dpr,o*e.dpr,s*e.dpr,c*e.dpr);e.fresh=f(e.inked??l,l),e.inked=l}(e,t,n)});e.direct=s,s&&M&&(e.bgTex=F(e.bgTex,e.bgCanvas),e.fresh=[0,0,e.devW,e.devH]);let u=e.u;u.size[0]=e.devW,u.size[1]=e.devH,u.unit=n.unit*e.dpr,u.devicePx=1/(n.unit*e.dpr),u.blurShift=Math.log2(Math.max(n.unit*e.dpr/o,.001)),u.center[0]=l.x,u.center[1]=l.y,u.half[0]=Math.max(l.hx,.5),u.half[1]=Math.max(l.hy,.5),u.radius=Math.max(0,Math.min(l.radius,Math.min(l.hx,l.hy)-.5)),u.bevel=Math.max(l.bevel,1),u.refract=l.refract,u.mag=l.mag,u.disp=l.disp,u.blurC=l.blurCenter,u.blurE=l.blurEdge,u.frost=l.frost,u.rim=l.rim,u.caustic=l.caustic,u.inner=l.inner,u.topRefl=l.topRefl,u.shOp=l.shadowOpacity,u.shSoft=l.shadowSoftness,u.shOff=l.shadowOffset,u.stretch[0]=l.stretchX,u.stretch[1]=l.stretchY,u.shift[0]=l.shiftX,u.shift[1]=0,g(u.frostCenter,l.frostCenter??a.frostCenter),g(u.frostEdge,l.frostEdge??a.frostEdge),(t||!e.surface)&&(e.surface=getComputedStyle(e.canvas).getPropertyValue(`--glass-surface`).trim()||a.surface),g(u.surface,e.surface.startsWith(`#`)?e.surface:a.surface),u.lensOn=l.visible===!1?0:1,e.lensX=l.x,e.lensY=l.y,e.lensHx=l.visible===!1?0:l.hx*l.stretchX,e.lensHy=l.visible===!1?0:l.hy*l.stretchY,X(e,n),Q(e)}let $=0;function ae(e){R=0;let t=$?Math.min((e-$)/1e3,1/30):1/60;$=e;let n=+!!K.active,r=K.mix;K.mix=L.matches?n:K.mix+(n-K.mix)*Math.min(1,t*6),Math.abs(K.mix-n)<.002&&(K.mix=n);let i=K.moved||K.mix!==r;K.moved=!1;let a=K.mix!==n;for(let e of I){let n=e.spec(),r=n.step?.(t,L.matches)??!1;if(r&&(a=!0),!e.visible)continue;let o=ne(e,n,t,L.matches);if(o.moving&&(a=!0),r||e.dirty){let t=e.dirty;e.dirty=!1,ie(e,t)}else if(i&&e.devW>0){let t=e.spec();(t.cursorLight&&X(e,t)||o.changed)&&Q(e)}else o.changed&&e.devW>0&&Q(e)}Z.length&&function(){let e=Z.length>1;e&&(T!==v.width||E!==v.height)&&(T=v.width,E=v.height,S.renderbufferStorage(S.RENDERBUFFER,S.RGBA8,T,E));let t=[],n=()=>{for(let{v:e,part:n,x:r,y:i}of t.splice(0)){let[t,a,o,s]=n,c=o-t,l=s-a;e.ctx.clearRect(t,a,c,l),e.ctx.drawImage(v,r,v.height-i-l,c,l,t,a,c,l)}},r=0,i=0,a=0;for(let o of Z){let s=o.low+o.devH;e&&S.bindFramebuffer(S.FRAMEBUFFER,w),S.viewport(0,o.low,o.devW,o.devH),S.bindTexture(S.TEXTURE_2D,o.bgTex),S.bufferSubData(S.UNIFORM_BUFFER,0,o.sent);for(let[e,t,n,r]of o.parts)S.scissor(e,s-r,n-e,r-t),S.drawArrays(S.TRIANGLES,0,6);e&&S.bindFramebuffer(S.DRAW_FRAMEBUFFER,null);for(let c of o.parts){let[l,u,d,f]=c,p=d-l,m=f-u;e?(r+p>v.width&&(i+=a,r=a=0),i+m>v.height&&(n(),r=i=a=0),S.scissor(r,i,p,m),t.length||S.clear(S.COLOR_BUFFER_BIT),S.blitFramebuffer(l,s-f,d,s-u,r,i,r+p,i+m,S.COLOR_BUFFER_BIT,S.NEAREST),t.push({v:o,part:c,x:r,y:i}),r+=p,a=Math.max(a,m)):t.push({v:o,part:c,x:l,y:s-f})}}n(),e&&S.bindFramebuffer(S.FRAMEBUFFER,null),Z.length=0}(),a?R=requestAnimationFrame(ae):$=0}return z(),{async createView(e,t,n){let r={canvas:e,ctx:e.getContext(`2d`,{willReadFrequently:!1}),spec:t,onGone:n,bgCanvas:m(),bgTex:null,painted:null,direct:!0,inked:null,fresh:null,sent:null,low:0,lens:[0,0,0,0],parts:[],u:{size:[1,1],unit:1,devicePx:1,blurShift:0,center:[0,0],half:[1,1],radius:1,bevel:1,refract:0,mag:0,disp:0,blurC:.35,blurE:2.2,frost:0,rim:.55,caustic:.08,inner:.1,topRefl:.3,shOp:.12,shSoft:34,shOff:22,stretch:[1,1],shift:[0,0],frostCenter:[.98,.98,.99],frostEdge:[.89,.89,.91],surface:[.87,.87,.89],lensOn:1,lightDir:[0,-1],lightMix:0,light:[0,0,1,0]},devW:0,devH:0,dpr:0,dirty:!0,visible:!0,surface:``,lensX:0,lensY:0,aim:9999,lensHx:0,lensHy:0,light:{glow:{x:0,v:0},x:0,y:0,press:!1,key:!1}};I.add(r);for(let t of[e,r.bgCanvas])t.addEventListener(`contextrestored`,()=>r.painted=r.sent=null);return B&&n(!0),U.observe(e),G(r,t()),z(),{invalidate:()=>{r.dirty=!0,z()},dispose:()=>{I.delete(r),U.unobserve(e),S.deleteTexture(r.bgTex)}}}}}var y=null;function b(e){return y??=v(e)}export{b as getGlassRuntime};