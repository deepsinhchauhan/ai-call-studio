/* Shared by the dashboard and Node's built-in test runner; no build step. */
(function (root) {
  'use strict';
  function toDate(value) {
    if (typeof value !== 'string' || !value) return null;
    const date = new Date(/Z$|[+-]\d\d:\d\d$/i.test(value) ? value : value + 'Z');
    return Number.isNaN(date.getTime()) ? null : date;
  }

  function sortCalls(rows) {
    return [...rows].sort((a, b) => {
      const aTime = toDate(a.started_at)?.getTime() ?? -Infinity;
      const bTime = toDate(b.started_at)?.getTime() ?? -Infinity;
      if (aTime !== bTime) return aTime < bTime ? 1 : -1;
      // Date truncates microseconds, while MySQL DATETIME(6) preserves them.
      const remainder = row => ((row.started_at || '').match(/\.(\d+)/)?.[1] || '').padEnd(6, '0').slice(3, 6);
      const aFraction = remainder(a), bFraction = remainder(b);
      if (aFraction !== bFraction) return aFraction < bFraction ? 1 : -1;
      return String(b.id).localeCompare(String(a.id));
    });
  }

  function selection(rows, current, manual, page) {
    const sorted = sortCalls(rows);
    const active = sorted.find(row => ['active','dialing','connecting'].includes(row.status));
    if (page === 'Live calls') return {id: active?.id || null, manual: false};
    if (manual && sorted.some(row => row.id === current)) return {id: current, manual: true};
    return {id: sorted[0]?.id || null, manual: false};
  }

  function scrollSnapshot(element, callId) {
    return element ? {
      callId,
      top: element.scrollTop,
      following: element.scrollHeight - element.scrollTop - element.clientHeight < 60
    } : null;
  }

  function scrollTarget(snapshot, callId, scrollHeight) {
    return !snapshot || snapshot.callId !== callId || snapshot.following ? scrollHeight : snapshot.top;
  }

  const api = {toDate, sortCalls, selection, scrollSnapshot, scrollTarget};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.CallState = api;
})(typeof globalThis === 'undefined' ? this : globalThis);
