export function episodeNumberFromName(value) {
  const name = String(value || '').trim();
  if (!name) return null;
  const patterns = [
    /第\s*0*(\d+)\s*集/i,
    /\bEP?\s*[-_ ]?\s*0*(\d+)(?:[^\d]|$)/i,
    /(?:^|[^\d])0*(\d+)\s*集(?:[^\d]|$)/i,
    /(?:^|[^\d])0*(\d+)\s*$/i,
  ];
  for (const pattern of patterns) {
    const match = name.match(pattern);
    if (match) return Number(match[1]);
  }
  return null;
}

export function buildAutomaticEpisodeMappings(timelines, episodes, selectedIndexes) {
  const selected = selectedIndexes instanceof Set ? selectedIndexes : new Set(selectedIndexes || []);
  const byNumber = new Map();
  for (const episode of episodes || []) {
    const number = Number(episode.episode_no);
    if (!Number.isInteger(number) || number <= 0) continue;
    if (!byNumber.has(number)) byNumber.set(number, []);
    byNumber.get(number).push(episode);
  }
  const mappings = {};
  const usedEpisodes = new Set();
  for (const timeline of timelines || []) {
    if (!selected.has(timeline.index)) continue;
    const number = episodeNumberFromName(timeline.name);
    const matches = number === null ? [] : (byNumber.get(number) || []);
    if (matches.length === 1 && !usedEpisodes.has(String(matches[0].id))) {
      mappings[timeline.index] = String(matches[0].id);
      usedEpisodes.add(String(matches[0].id));
    } else {
      mappings[timeline.index] = '';
    }
  }
  return mappings;
}

export function validateEpisodeMappings(timelines, episodes, selectedIndexes, mappings) {
  const selected = selectedIndexes instanceof Set ? selectedIndexes : new Set(selectedIndexes || []);
  const timelineByIndex = new Map((timelines || []).map(item => [item.index, item]));
  const episodeById = new Map((episodes || []).map(item => [String(item.id), item]));
  const episodeOwners = new Map();
  const errors = {};

  for (const timelineIndex of selected) {
    const timeline = timelineByIndex.get(timelineIndex);
    const episodeId = String(mappings?.[timelineIndex] || '');
    if (!timeline) {
      errors[timelineIndex] = '时间线已不存在，请刷新后重试。';
      continue;
    }
    if (!episodeId) {
      errors[timelineIndex] = '请选择对应的剧本分集。';
      continue;
    }
    if (!episodeById.has(episodeId)) {
      errors[timelineIndex] = '所选分集不属于当前剧本。';
      continue;
    }
    if (episodeOwners.has(episodeId)) {
      const firstIndex = episodeOwners.get(episodeId);
      errors[firstIndex] = '同一剧本分集不能关联多条时间线。';
      errors[timelineIndex] = '同一剧本分集不能关联多条时间线。';
      continue;
    }
    episodeOwners.set(episodeId, timelineIndex);
  }

  return {
    valid: selected.size > 0 && Object.keys(errors).length === 0,
    errors,
  };
}
