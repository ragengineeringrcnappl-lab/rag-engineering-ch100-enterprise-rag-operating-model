import React from "react";

// Stepper that animates through the stages of a query or a bundle lifecycle.
// skipAfterFail: steps after a failed step (except the last, which always runs) are shown as skipped.
export default function Pipeline({ steps, activeIndex = -1, failedIndex = -1, skipAfterFail = false }) {
  return (
    <ol className="pipeline">
      {steps.map((step, i) => {
        const skipped = skipAfterFail && failedIndex >= 0 && i > failedIndex && i < steps.length - 1;
        const state = skipped ? "skipped" : i === failedIndex ? "failed" : i < activeIndex ? "done" : i === activeIndex ? "active" : "todo";
        return (
          <li key={step.key} className={`step ${state}`} style={{ animationDelay: `${i * 90}ms` }}>
            <div className="step-dot">{state === "done" ? "✓" : state === "failed" ? "✕" : state === "skipped" ? "–" : i + 1}</div>
            <div className="step-text">
              <div className="step-title">{step.label}</div>
              <div className="step-sub">{step.sub}</div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
