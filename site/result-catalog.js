// A catalog describes what this stand currently offers. It cannot establish
// where a submission was built or whether its reported conditions are true.
export function validResultCatalog(catalog) {
  return Boolean(catalog && catalog.agents && typeof catalog.agents === 'object' && !Array.isArray(catalog.agents)
    && Array.isArray(catalog.harnesses) && catalog.harnesses.every(x => typeof x === 'string')
    && Object.values(catalog.agents).every(a => a && Array.isArray(a.models) && a.models.every(x => typeof x === 'string')));
}

export function outsideCatalog(r, catalog) {
  if (!validResultCatalog(catalog)) return [];
  const agentKnown = r.declaredAgent && Object.hasOwn(catalog.agents, r.declaredAgent);
  const fields = [];
  if (r.declaredAgent && !agentKnown) fields.push('агент');
  const models = agentKnown ? catalog.agents[r.declaredAgent].models : Object.values(catalog.agents).flatMap(a => a.models);
  if ([r.model, r.declaredModel].some(value => value && !models.includes(value))) fields.push('модель');
  if ([r.harness, r.declaredHarness].some(value => value && !catalog.harnesses.includes(value))) fields.push('харнес');
  return fields;
}

export function inconsistentConditions(r) {
  const fields = [];
  if (r.model && r.declaredModel && r.model !== r.declaredModel) fields.push('модель');
  if (r.harness && r.declaredHarness && r.harness !== r.declaredHarness) fields.push('харнес');
  return fields;
}

export function catalogNotice(r, catalog) {
  const fields = outsideCatalog(r, catalog);
  return fields.length ? `Вне текущего каталога стенда: ${fields.join(', ')}. Возможна частная сборка; условия заявлены участником, происхождение сборки не подтверждено.` : '';
}
