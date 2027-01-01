/**
 * Draws the Earth from pictures by NASA, lit by the sun from where it is at this moment, in front
 * of stars that wander and blink.
 *
 * The graphics card does the work. It runs the small program below, a shader, once for every
 * pixel, to find out which place that pixel shows and how much light falls on it.
 *
 * The pictures are maps: the left edge is 180° west and the upper edge is the North Pole. The
 * README says where they are from. The clouds are not a photo. A program drew them, so they show
 * no real weather.
 */

import cloudsLarge from "@/assets/earth/clouds-large.webp";
import cloudsSmall from "@/assets/earth/clouds-small.webp";
import dayLarge from "@/assets/earth/day-large.webp";
import daySmall from "@/assets/earth/day-small.webp";
import nightLarge from "@/assets/earth/night-large.webp";
import nightSmall from "@/assets/earth/night-small.webp";

const PICTURES = {
  large: { dayMap: dayLarge, nightMap: nightLarge, cloudMap: cloudsLarge },
  small: { dayMap: daySmall, nightMap: nightSmall, cloudMap: cloudsSmall },
};

const DEGREE = Math.PI / 180;

/** How far the viewer is from the middle of the Earth. The Earth's own radius is 1. */
const DISTANCE = 2.6;

/**
 * After this many seconds, an hour, the stars do the same again. Every wave in their movement and
 * their blinking fits into it a whole number of times, so nobody sees a jump. The clock never grows
 * large either: the numbers of a graphics card have few digits, so after some hours there would be
 * none left for the parts of a second.
 */
const STAR_LOOP = 3600;

/** Degrees north of the equator and east of Greenwich. South and west are negative. */
export type Place = { latitude: number; longitude: number };

export type View = {
  /** The middle of the globe on the page, and its size, in CSS pixels. */
  x: number;
  y: number;
  radius: number;
  /** The place in the middle of the globe. */
  center: Place;
  /** The place where the sun is overhead. */
  sun: Place;
  /** The time for the stars, in seconds. While it stands still, so do they. */
  clock: number;
  /** True on a light page, where the air around the globe cannot glow. */
  onLight: boolean;
};

type Vector = [number, number, number];

// One triangle that covers the whole canvas.
const VERTEX_SHADER = `#version 300 es
void main() {
  gl_Position = vec4(gl_VertexID == 1 ? 3 : -1, gl_VertexID == 2 ? 3 : -1, 0, 1);
}`;

// Directions here belong to the Earth: x points to 0° east on the equator, y to 90° east,
// and z to the North Pole. Colors are amounts of light, which add up like real light does.
const FRAGMENT_SHADER = `#version 300 es
precision highp float;
precision highp int;

uniform float height;
uniform float ratio;
uniform float moment;
uniform vec2 middle;
uniform float radius;
uniform mat3 toEarth;
uniform vec3 sun;
uniform bool onLight;
uniform sampler2D dayMap, nightMap, cloudMap;

out vec4 pixel;

const float PI = 3.14159265;
const float DISTANCE = ${DISTANCE.toFixed(2)};
const vec3 AIR = vec3(0.17, 0.45, 1.0);
const vec3 AIR_AT_NIGHT = vec3(0.02, 0.055, 0.13);

// Squeeze any amount of light into what a screen can show.
vec3 expose(vec3 light) {
  return pow(1.0 - exp(-light * 1.5), vec3(1.0 / 2.2));
}

// Any other number gives a different sky. In this one, hardly any bright star ever wanders behind
// the headings of the start screen and the sign-in screen.
const int SKY = 431;

// Three random numbers from 0 to 1. The same input always gives the same ones, on every graphics
// card. That is why this counts with whole numbers.
vec3 random(uvec3 seed) {
  uvec3 n = seed * 1664525u + 1013904223u;
  for (int round = 0; round < 2; round++) {
    n.x += n.y * n.z;
    n.y += n.z * n.x;
    n.z += n.x * n.y;
    n ^= n >> 16u;
  }
  return vec3(n >> 8u) / 16777216.0;
}

// The light of the stars. The page is divided into squares, and chance decides whether there is a
// star in a square, and how it wanders in there. This is done three times, with larger squares for
// brighter stars. The squares are tilted, because the eye would notice rows and columns.
vec3 starlight() {
  // Lengths are in pixels of the page here, so that stars have the same size on every screen.
  vec2 spot = vec2(gl_FragCoord.x, height - gl_FragCoord.y) / ratio * mat2(0.8, 0.6, -0.6, 0.8);
  vec3 light = vec3(0);
  for (int kind = onLight ? 1 : 0; kind < 3; kind++) {
    float size = float[](20.0, 50.0, 120.0)[kind];
    float reach = float[](2.0, 4.0, 14.0)[kind];
    vec2 square = floor(spot / size);
    uvec3 star = uvec3(ivec3(square, SKY + kind));
    vec3 dice = random(star);
    if (dice.z > float[](0.3, 0.4, 0.4)[kind]) continue;

    // To the sides and up and down, a slow and a faster wave add up to a path that looks like
    // chance. No star has the path of another one. Each stays far enough from the border of its
    // square, because the next square knows nothing about it and would cut it off.
    vec3 first = random(star + 3000u);
    vec3 second = random(star + 4000u);
    vec2 slow = floor(float[](190.0, 115.0, 55.0)[kind] * mix(vec2(1), vec2(2.5), first.xy));
    vec2 fast = floor(slow * mix(vec2(1.4), vec2(2.3), second.xy));
    vec2 way = 0.65 * sin((moment * slow + dice.xy) * 2.0 * PI);
    way += 0.35 * sin((moment * fast + vec2(first.z, second.z)) * 2.0 * PI);
    float away = distance(spot, (square + 0.5) * size + way * (0.5 * size - reach));
    if (away > reach) continue;

    // Two waves of different lengths make a rhythm that nobody can predict.
    vec3 start = random(star + 1000u);
    vec3 more = random(star + 2000u);
    vec2 times = floor(mix(vec2(540, 300), vec2(1260, 900), more.xy));
    vec2 waves = sin((moment * times + start.xy) * 2.0 * PI);
    float blink = mix(0.03, 1.0, smoothstep(-1.1, 1.1, waves.x + waves.y));

    // A star is never narrower than a pixel of the screen. Otherwise it could fall between two.
    float width = max(float[](0.5, 0.7, 1.0)[kind], 0.6 / ratio);
    float shape = exp(-0.5 * away * away / (width * width));
    // The brightest ones have a halo.
    if (kind == 2) shape += 0.012 * exp(-away / 3.0) * pow(1.0 - away / reach, 2.0);

    // Most are nearly white, and a few are orange or blue.
    vec3 tint = start.z < 0.1 ? vec3(1.0, 0.68, 0.4) : start.z < 0.2 ? vec3(0.45, 0.66, 1.0) : vec3(0.78, 0.88, 1.0);
    light += tint * shape * blink * float[](0.16, 0.7, 2.6)[kind] * mix(0.3, 1.0, more.z);
  }
  return light;
}

void main() {
  // The point where the line of sight meets the ground, or passes closest to it.
  vec2 spot = (gl_FragCoord.xy - middle) / radius;
  vec3 ray = normalize(vec3(spot, -sqrt(DISTANCE * DISTANCE - 1.0)));
  float nearest = -DISTANCE * ray.z;
  float depth = nearest * nearest - DISTANCE * DISTANCE + 1.0;
  vec3 point = vec3(0, 0, DISTANCE) + ray * (nearest - sqrt(max(depth, 0.0)));

  // 1 where the sun is overhead, 0 where it rises or sets, negative at night.
  vec3 up = toEarth * normalize(point);
  float sunHeight = dot(up, sun);

  // The air is blue, and red where the sun is low.
  float low = smoothstep(-0.16, -0.02, sunHeight) * (1.0 - smoothstep(-0.02, 0.2, sunHeight));
  vec3 air = mix(AIR, vec3(1.0, 0.5, 0.28), low * 0.6);
  float airLight = smoothstep(-0.22, 0.28, sunHeight);

  // The same point on the maps, and how far the next pixel is from it. The step
  // from 180° east to 180° west is no real distance, so it is taken out.
  vec2 place = vec2(atan(up.y, up.x) / (2.0 * PI) + 0.5, 0.5 - asin(clamp(up.z, -1.0, 1.0)) / PI);
  vec2 right = dFdx(place);
  vec2 above = dFdy(place);
  right.x -= round(right.x);
  above.x -= round(above.x);

  float cover = clamp((1.0 - length(spot)) * radius + 0.5, 0.0, 1.0);
  vec4 globe = vec4(0);
  vec4 beside = vec4(0);

  if (cover > 0.0) {
    // The direction on the maps from which the sunlight comes.
    float ring = max(length(up.xy), 0.05);
    vec3 east = vec3(-up.y, up.x, 0) / ring;
    vec2 sunward = vec2(dot(sun, east) / ring / (2.0 * PI), -dot(sun, cross(up, east)) / PI);

    vec3 ground = textureGrad(dayMap, place, right, above).rgb;
    float cloud = textureGrad(cloudMap, place, right, above).r;
    float shadow = textureGrad(cloudMap, place + sunward * 0.012, right, above).r;
    float slope = cloud - textureGrad(cloudMap, place + sunward * 0.005, right, above).r;

    // NASA's map shows the sea floor. From space, most of the sea is plain dark blue.
    float water = smoothstep(0.1, 0.5, (ground.b - ground.r) / (ground.b + ground.r + 0.004));
    ground = mix(ground, vec3(0.004, 0.022, 0.07), water * 0.65);

    // Day: sunlight on the ground and its reflection on the sea, then the clouds above them.
    vec3 toViewer = toEarth * -ray;
    float direct = max(sunHeight, 0.0);
    float dusk = smoothstep(-0.16, 0.12, sunHeight);
    vec3 sunlight = mix(vec3(1.0, 0.5, 0.26), vec3(1.0, 0.97, 0.92), smoothstep(-0.02, 0.3, sunHeight));
    float glint = pow(max(dot(up, normalize(sun + toViewer)), 0.0), 150.0) * water * (1.0 - cloud);
    vec3 day = ground * (1.0 - 0.55 * shadow) * pow(direct, 0.85) * 3.6;
    day += glint * 0.4 * smoothstep(0.0, 0.2, sunHeight);
    float cloudLight = (0.13 + 1.28 * pow(direct, 0.75)) * clamp(1.0 + slope * 2.4, 0.4, 1.5);
    day = mix(day, vec3(cloudLight * dusk), cloud * 0.93) * sunlight;

    // Night: moonlight and the lamps of the cities.
    vec3 dark = textureGrad(nightMap, place, right, above).rgb;
    float lamps = smoothstep(0.03, 0.22, dark.r - dark.b * 0.55);
    vec3 night = dark * (vec3(0.32, 0.5, 0.68) + lamps * vec3(5.5, 3.9, 2.0));
    night += ground * vec3(0.018, 0.03, 0.055) + vec3(0.0006, 0.0014, 0.0038);
    night = night * (1.0 - 0.8 * cloud) + cloud * vec3(0.01, 0.016, 0.03);
    vec3 light = day + night * (1.0 - dusk);

    // The air in front of the ground is a veil that gets thicker towards the edge.
    float facing = max(dot(up, toViewer), 0.0);
    float veil = 1.0 - exp(-0.045 / max(facing, 0.03));
    light = mix(light, mix(AIR, air, veil) * airLight * 0.95, veil * (0.2 + 0.8 * airLight));
    light += AIR_AT_NIGHT * pow(1.0 - facing, 5.0);
    globe = vec4(expose(light), 1);
  }

  if (cover < 1.0) {
    // Beside the globe there is only the glow of the air. On a light page, where nothing can
    // glow, it is a haze instead.
    float altitude = length(point) - 1.0;
    float glow = 0.95 * exp(-altitude / 0.013) + 0.1 * exp(-altitude / 0.045);
    vec3 stars = starlight() * max(1.0 - glow, 0.0);
    vec3 shine = expose((air * airLight * 1.25 + AIR_AT_NIGHT * 0.9) * glow + stars);
    beside = vec4(shine, max(shine.r, max(shine.g, shine.b)));
    if (onLight) {
      beside = vec4(mix(vec3(0.62, 0.8, 1.0), vec3(0.42, 0.68, 1.0), glow), 1);
      beside *= min(glow * 0.75, 1.0) * mix(0.35, 1.0, airLight) * 0.8;
      beside += vec4(0.08, 0.31, 0.78, 1) * min(length(stars), 1.0) * 0.5 * (1.0 - beside.a);
    }
  }

  pixel = mix(beside, globe, cover);
}`;

/**
 * Get the pictures and prepare the graphics card.
 *
 * Returns a function that draws the Earth and one that frees the memory again, or nothing if
 * this computer cannot do it. It fails when a picture cannot be loaded or the signal stops it.
 */
export async function createEarth(canvas: HTMLCanvasElement, size: keyof typeof PICTURES, signal: AbortSignal) {
  const gl = canvas.getContext("webgl2", { antialias: false });
  if (!gl) return undefined;

  const maps = await Promise.all(
    Object.entries(PICTURES[size]).map(async ([name, picture]) => {
      const response = await fetch(picture.src, { signal });
      const image = await createImageBitmap(await response.blob(), { colorSpaceConversion: "none" });
      return { name, image };
    }),
  );
  signal.throwIfAborted();

  const program = gl.createProgram();
  for (const [type, source] of [
    [gl.VERTEX_SHADER, VERTEX_SHADER],
    [gl.FRAGMENT_SHADER, FRAGMENT_SHADER],
  ] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return undefined;
  gl.useProgram(program);

  // Keeps the ground sharp towards the edge, where it is seen from the side.
  const sharper = gl.getExtension("EXT_texture_filter_anisotropic");
  const textures = maps.map(({ name, image }, unit) => {
    const texture = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.SRGB8_ALPHA8, gl.RGBA, gl.UNSIGNED_BYTE, image);
    image.close();
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    if (sharper) gl.texParameterf(gl.TEXTURE_2D, sharper.TEXTURE_MAX_ANISOTROPY_EXT, 8);
    gl.uniform1i(gl.getUniformLocation(program, name), unit);
    return texture;
  });

  const heightOfPage = gl.getUniformLocation(program, "height");
  const pixelRatio = gl.getUniformLocation(program, "ratio");
  const moment = gl.getUniformLocation(program, "moment");
  const middle = gl.getUniformLocation(program, "middle");
  const radius = gl.getUniformLocation(program, "radius");
  const toEarth = gl.getUniformLocation(program, "toEarth");
  const sun = gl.getUniformLocation(program, "sun");
  const onLight = gl.getUniformLocation(program, "onLight");

  function draw(view: View) {
    const { clientWidth, clientHeight } = canvas;
    // Very large screens get fewer pixels than they have. The Earth turns smoothly that way.
    const ratio = Math.min(window.devicePixelRatio, 2, Math.sqrt(3e6 / (clientWidth * clientHeight)));
    const width = Math.round(clientWidth * ratio);
    const height = Math.round(clientHeight * ratio);
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }

    gl!.viewport(0, 0, width, height);
    gl!.uniform1f(heightOfPage, height);
    gl!.uniform1f(pixelRatio, ratio);
    gl!.uniform1f(moment, (view.clock / STAR_LOOP) % 1);
    gl!.uniform2f(middle, view.x * ratio, height - view.y * ratio);
    gl!.uniform1f(radius, view.radius * ratio);
    gl!.uniformMatrix3fv(toEarth, false, directionsAt(view.center).flat());
    gl!.uniform3fv(sun, directionsAt(view.sun)[2]);
    gl!.uniform1i(onLight, view.onLight ? 1 : 0);
    gl!.drawArrays(gl!.TRIANGLES, 0, 3);
  }

  function dispose() {
    textures.forEach((texture) => gl!.deleteTexture(texture));
    gl!.deleteProgram(program);
  }

  return { draw, dispose };
}

/** The directions to the east, to the north and straight up at a place. */
function directionsAt({ latitude, longitude }: Place): [Vector, Vector, Vector] {
  const sinLatitude = Math.sin(latitude * DEGREE);
  const cosLatitude = Math.cos(latitude * DEGREE);
  const sinLongitude = Math.sin(longitude * DEGREE);
  const cosLongitude = Math.cos(longitude * DEGREE);
  return [
    [-sinLongitude, cosLongitude, 0],
    [-sinLatitude * cosLongitude, -sinLatitude * sinLongitude, cosLatitude],
    [cosLatitude * cosLongitude, cosLatitude * sinLongitude, sinLatitude],
  ];
}

/** Where a place appears on the page. Its visibility falls to 0 when it reaches the edge. */
export function findOnPage(place: Place, view: View) {
  const point = directionsAt(place)[2];
  const [right, up, near] = directionsAt(view.center).map((direction) =>
    direction.reduce((sum, value, axis) => sum + value * point[axis], 0),
  );
  const scale = (view.radius * Math.sqrt(DISTANCE ** 2 - 1)) / (DISTANCE - near);
  return {
    x: view.x + right * scale,
    y: view.y - up * scale,
    visibility: Math.min(Math.max((near - 1 / DISTANCE) * 6, 0), 1),
  };
}

/** Where the sun is overhead at a moment. Close enough for a picture: within a few degrees. */
export function findSun(date: Date): Place {
  const dayOfYear = (date.getTime() - Date.UTC(date.getUTCFullYear(), 0, 1)) / 86_400_000;
  const hour = date.getUTCHours() + date.getUTCMinutes() / 60;
  return {
    latitude: -23.4 * Math.cos(((dayOfYear + 10) / 365.25) * 2 * Math.PI),
    longitude: (12 - hour) * 15,
  };
}

/** Bring an angle into the range from -180 to 180 degrees. */
export function wrap(angle: number): number {
  return ((((angle + 180) % 360) + 360) % 360) - 180;
}
