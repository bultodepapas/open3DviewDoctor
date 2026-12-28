// An abstract stack of section planes, independent of any study or anatomy.
const svg = (tag, attrs, ...children) => {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  node.append(...children);
  return node;
};

export function planes() {
  const colors = [
    ['#60caff', '#185adf', '#1738a7'],
    ['#87f7fd', '#12b3ef', '#0d6cd8'],
    ['#effeff', '#7edfff', '#4081ff'],
  ];
  const gradient = (stops, i) => svg('linearGradient', { id: `plane${i}`, x2: '75%', y2: '95%' },
    ...stops.map((color, j) => svg('stop', { offset: j / 2, 'stop-color': color })));
  const rect = (attrs) => svg('rect', { x: -88, y: -88, width: 176, height: 176, rx: 28, ...attrs });
  const plane = (i) => svg('g', { transform: `translate(160 ${186 - 48 * i}) scale(1 .6) rotate(-36)` },
    rect({ fill: colors[i][2], opacity: 0.75, transform: 'translate(-4 5)' }),
    rect({ fill: `url(#plane${i})`, 'fill-opacity': 0.84, stroke: 'white', 'stroke-width': 2 }),
    svg('g', { stroke: 'white', fill: 'none', opacity: i === 2 ? 0.94 : 0.65 },
      ...[26, 42, 58, 72].map((r) => svg('circle', { r, 'stroke-width': r === 58 ? 2.5 : 1 })),
      svg('path', { d: 'M-80 0H80M0-80V80M-68-50v-18h18M68 50v18H50M50-68h18v18M-50 68h-18V50', 'stroke-width': 2 }),
      svg('circle', { r: 8, fill: 'white' })));
  return svg('svg', { class: 'planes', viewBox: '0 0 320 280', 'aria-hidden': 'true' },
    svg('defs', {}, ...colors.map(gradient)), plane(0), plane(1), plane(2));
}
