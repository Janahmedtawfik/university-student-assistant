// Charts are drawn only from the numbers the server sent for the logged-in student.
const CHART = {
  layout: (extra) => Object.assign({
    margin: { l: 36, r: 12, t: 8, b: 36 }, height: 280, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "#ffffff",
    font: { family: getComputedStyle(document.body).fontFamily, size: 12, color: "#575e70" },
    legend: { orientation: "h", x: 0, y: 1.14 }, hovermode: "x unified",
    xaxis: { type: "category", showgrid: false, linecolor: "#cbc7bd", fixedrange: true, automargin: true },
  }, extra),
  config: { displayModeBar: false, responsive: true },
  gpa(node, data) {
    const values = [...data.semester, ...data.cumulative];
    const low = Math.max(0, Math.floor((Math.min(...values) - 0.3) * 2) / 2);
    Plotly.newPlot(node, [
      { x: data.labels, y: data.semester, name: "Semester GPA", mode: "lines+markers", line: { color: "#2457d6", width: 2.5 }, marker: { size: 8 }, hovertemplate: "%{y:.2f}" },
      { x: data.labels, y: data.cumulative, name: "Cumulative GPA", mode: "lines+markers", line: { color: "#b35309", width: 2, dash: "dash" }, marker: { size: 8, symbol: "diamond" }, hovertemplate: "%{y:.2f}" },
    ], this.layout({ yaxis: { range: [low, (data.scale || 4) + 0.1], gridcolor: "#eeebe4", fixedrange: true, tickformat: ".1f" } }), this.config);
  },
  hours(node, data) {
    Plotly.newPlot(node, [{ type: "bar", x: data.labels, y: data.hours, marker: { color: "#2457d6" }, hovertemplate: "%{y} hours<extra></extra>" }],
      this.layout({ showlegend: false, bargap: 0.45, yaxis: { gridcolor: "#eeebe4", fixedrange: true, rangemode: "tozero" } }), this.config);
  },
};
const source = document.getElementById("chart-data");
if (source) {
  const data = JSON.parse(source.textContent);
  const gpaNode = document.getElementById("gpa-chart");
  const hoursNode = document.getElementById("hours-chart");
  if (window.Plotly && data.labels.length) {
    if (gpaNode) CHART.gpa(gpaNode, data);
    if (hoursNode) CHART.hours(hoursNode, data);
  } else if (gpaNode && !window.Plotly) {
    gpaNode.textContent = "The chart could not be loaded.";
  }
}
