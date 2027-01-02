"use strict";

const PRELOAD_AHEAD = 4;
const PRELOAD_BEHIND = 2;
const NO_IMAGE =
  "No preview to show. This photo may not have one, or photopost may have stopped.";

const KEEP = { decision: "keep" };
const CULL = { decision: "cull" };
const CULL_DUPLICATE = { decision: "cull", cull_reason: "duplicate" };
const CLEARED = { decision: "cleared" };

const ACTIONS = {
  ArrowRight: () => move(1),
  ArrowLeft: () => move(-1),
  k: () => mark(KEEP),
  x: () => mark(CULL),
  d: () => mark(CULL_DUPLICATE),
  u: undo,
};
const REPEATABLE = ["ArrowRight", "ArrowLeft"]; // while the key is held down

let photos = [];
let current = 0;
const marked = []; // positions of the photos marked since the page opened
const images = new Map(); // photo hash to its image, for the photos nearby

// Actions run one at a time, in the order the keys were pressed. After a failure
// the ones still waiting are dropped, since they were meant for later photos.
let queue = Promise.resolve();
let failures = 0;

const element = (id) => document.getElementById(id);

async function start() {
  const response = await fetch("/api/photos");
  const body = await response.json();
  if (!response.ok) throw new Error(body.error);
  photos = body.photos;
  element("game").textContent = body.game;
  document.title = `${body.game} – photopost`;
  current = Math.max(0, photos.findIndex((photo) => !photo.decision));
  show();
  document.addEventListener("keydown", pressed);
}

function pressed(event) {
  if (event.metaKey || event.ctrlKey || event.altKey) return; // browser shortcuts
  const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
  if (!Object.hasOwn(ACTIONS, key)) return;
  event.preventDefault();
  if (event.repeat && !REPEATABLE.includes(key)) return;
  const failuresBefore = failures;
  queue = queue.then(async () => {
    if (failures !== failuresBefore) return;
    try {
      element("message").textContent = "";
      await ACTIONS[key]();
    } catch (error) {
      failures += 1;
      element("message").textContent = error.message;
    }
  });
}

function move(step) {
  current = Math.min(Math.max(current + step, 0), photos.length - 1);
  show();
}

async function mark(decision) {
  await save(photos[current], decision);
  marked.push(current);
  move(1);
}

async function undo() {
  if (!marked.length) {
    element("message").textContent = "Nothing to undo since this page was opened.";
    return;
  }
  const position = marked.at(-1);
  await save(photos[position], CLEARED);
  marked.pop();
  current = position;
  show();
}

async function save(photo, decision) {
  let response;
  try {
    response = await fetch(`/api/photos/${photo.hash}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(decision),
      keepalive: true, // finish saving even if the page is closed
    });
  } catch {
    throw new Error("Not saved. Is photopost still running in the terminal?");
  }
  const body = await response.json();
  if (!response.ok) throw new Error(`Not saved. ${body.error}`);
  Object.assign(photo, body);
}

function show() {
  const photo = photos[current];
  const left = photos.filter((each) => !each.decision).length;
  element("left").textContent = left
    ? `${left.toLocaleString()} left to review`
    : "Every photo has a decision";
  element("name").textContent = photo.name;
  element("position").textContent =
    `${(current + 1).toLocaleString()} of ${photos.length.toLocaleString()}`;
  showBurst(photo.burst);
  showDecision(photo);
  showCameraData(photo);
  preload();
  showImage(photo);
}

function showBurst(burst) {
  element("burst").textContent = burst
    ? `Burst ${burst.number.toLocaleString()}, photo ${burst.position} of ${burst.size}`
    : "";
}

function showDecision(photo) {
  const names = { keep: "Keep", cull: "Cull", duplicate: "Cull: duplicate" };
  const decision = photo.cull_reason ?? photo.decision;
  element("decision").textContent = names[decision] ?? "No decision";
  element("decision").className = decision ?? "";
}

function showCameraData(photo) {
  const rows = [
    ["Time", photo.captured_at?.slice(11, 22)],
    ["Shutter", photo.shutter_seconds && shutter(photo.shutter_seconds)],
    ["Aperture", photo.aperture && `f/${photo.aperture}`],
    ["ISO", photo.iso?.toLocaleString()],
    ["Lens", photo.focal_length_mm && `${Math.round(photo.focal_length_mm)} mm`],
    ["Camera", photo.camera_model],
  ];
  element("camera").replaceChildren(
    ...rows
      .filter(([, value]) => value)
      .flatMap(([label, value]) => [text("dt", label), text("dd", value)]),
  );
}

function shutter(seconds) {
  return seconds < 0.3 ? `1/${Math.round(1 / seconds)} s` : `${seconds} s`;
}

function text(tag, content) {
  const node = document.createElement(tag);
  node.textContent = content;
  return node;
}

function preload() {
  const nearby = photos.slice(
    Math.max(0, current - PRELOAD_BEHIND),
    current + PRELOAD_AHEAD + 1,
  );
  const hashes = new Set(nearby.map((photo) => photo.hash));
  for (const hash of images.keys()) {
    if (!hashes.has(hash)) images.delete(hash);
  }
  for (const photo of [photos[current], ...nearby]) {
    if (images.has(photo.hash)) continue;
    const image = new Image();
    image.alt = photo.name;
    image.addEventListener("error", () => {
      image.dataset.failed = "true";
      if (photo === photos[current]) showImage(photo);
    });
    image.src = `/previews/${photo.hash}`;
    images.set(photo.hash, image);
  }
}

// Each photo has its own image element, so the last photo is never on screen
// under the next one's name.
function showImage(photo) {
  const image = images.get(photo.hash);
  element("photo").replaceChildren(
    image.dataset.failed ? text("p", NO_IMAGE) : image,
  );
}

start().catch((error) => {
  element("message").textContent = `The photos can't be loaded. ${error.message}`;
});
