/**
 * Inline SVG Trend Renderer (Zero external dependencies)
 */
(function (global) {
  "use strict";

  function renderTrendSvg(container, points, options) {
    container.innerHTML = "";
    if (!points || points.length === 0) {
      container.textContent = "추이 데이터가 없습니다.";
      return;
    }

    const hasCur = options && options.hasCurrent;
    const hasTot = options && options.hasTotal;
    const width = 440;
    const height = 180;
    const pad = { top: 24, right: 24, bottom: 32, left: 44 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;

    const values = [];
    points.forEach((p) => {
      if (hasCur && p.cur !== null && p.cur !== undefined) values.push(p.cur);
      if (hasTot && p.tot !== null && p.tot !== undefined) values.push(p.tot);
    });

    if (values.length === 0) {
      container.textContent = "표시할 수치 데이터가 없습니다.";
      return;
    }

    let minV = Math.min(...values);
    let maxV = Math.max(...values);
    if (minV === maxV) {
      minV = Math.max(0, minV - 5);
      maxV = maxV + 5;
    } else {
      const margin = Math.max(1, Math.round((maxV - minV) * 0.15));
      minV = Math.max(0, minV - margin);
      maxV = maxV + margin;
    }

    const xFor = (idx) => {
      if (points.length === 1) return pad.left + plotW / 2;
      return pad.left + (idx / (points.length - 1)) * plotW;
    };
    const yFor = (val) => {
      return pad.top + plotH - ((val - minV) / (maxV - minV)) * plotH;
    };

    const svgNS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(svgNS, "svg");
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    svg.setAttribute("class", "trend-svg");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "연도별 크레딧 추이 그래프");

    // Horizontal grid lines (min, mid, max)
    [minV, Math.round((minV + maxV) / 2), maxV].forEach((val) => {
      const y = yFor(val);
      const line = document.createElementNS(svgNS, "line");
      line.setAttribute("x1", pad.left);
      line.setAttribute("y1", y);
      line.setAttribute("x2", width - pad.right);
      line.setAttribute("y2", y);
      line.setAttribute("stroke", "#d1d5db");
      line.setAttribute("stroke-dasharray", "3 3");
      svg.appendChild(line);

      const lbl = document.createElementNS(svgNS, "text");
      lbl.setAttribute("x", pad.left - 6);
      lbl.setAttribute("y", y + 4);
      lbl.setAttribute("text-anchor", "end");
      lbl.setAttribute("font-size", "10");
      lbl.setAttribute("fill", "#6b7280");
      lbl.textContent = String(val);
      svg.appendChild(lbl);
    });

    // X axis labels (use short 'YY notation when > 8 points to avoid crowding)
    const useShortYear = points.length > 8;
    points.forEach((p, idx) => {
      const x = xFor(idx);
      const lbl = document.createElementNS(svgNS, "text");
      lbl.setAttribute("x", x);
      lbl.setAttribute("y", height - 8);
      lbl.setAttribute("text-anchor", "middle");
      lbl.setAttribute("font-size", useShortYear ? "9.5" : "11");
      lbl.setAttribute("fill", "#4b5563");
      lbl.textContent = useShortYear && /^\d{4}$/.test(p.label) ? `'${p.label.slice(2)}` : p.label;
      svg.appendChild(lbl);
    });

    function drawSeries(key, color, labelOffset) {
      const validPts = points
        .map((p, idx) => ({ x: xFor(idx), y: p[key] != null ? yFor(p[key]) : null, val: p[key] }))
        .filter((pt) => pt.y !== null);

      if (validPts.length === 0) return;

      if (validPts.length > 1) {
        const path = document.createElementNS(svgNS, "path");
        const d = validPts.map((pt, i) => `${i === 0 ? "M" : "L"}${pt.x.toFixed(1)},${pt.y.toFixed(1)}`).join(" ");
        path.setAttribute("d", d);
        path.setAttribute("fill", "none");
        path.setAttribute("stroke", color);
        path.setAttribute("stroke-width", "2.5");
        svg.appendChild(path);
      }

      validPts.forEach((pt) => {
        const circle = document.createElementNS(svgNS, "circle");
        circle.setAttribute("cx", pt.x);
        circle.setAttribute("cy", pt.y);
        circle.setAttribute("r", "4");
        circle.setAttribute("fill", color);
        svg.appendChild(circle);

        const txt = document.createElementNS(svgNS, "text");
        txt.setAttribute("x", pt.x);
        txt.setAttribute("y", pt.y + labelOffset);
        txt.setAttribute("text-anchor", "middle");
        txt.setAttribute("font-size", "10");
        txt.setAttribute("font-weight", "600");
        txt.setAttribute("fill", color);
        txt.textContent = String(pt.val);
        svg.appendChild(txt);
      });
    }

    if (hasTot) drawSeries("tot", "#047857", -8);
    if (hasCur) drawSeries("cur", "#1d4ed8", hasTot ? 14 : -8);

    container.appendChild(svg);
  }

  global.TrendChart = { render: renderTrendSvg };
})(window);
