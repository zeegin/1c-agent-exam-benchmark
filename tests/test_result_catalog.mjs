import assert from 'node:assert/strict';
import {test} from 'node:test';
import {validResultCatalog, outsideCatalog, catalogNotice, inconsistentConditions} from '../site/result-catalog.js';

const catalog = {agents: {codex: {models: ['gpt-6.1-sol']}, claude: {models: ['claude-opus']}},
  harnesses: ['none', 'unica-0.15.0-rc.1']};

test('models and harnesses supplied by the stand have no warning', () => {
  assert.deepEqual(outsideCatalog({declaredAgent: 'codex', model: 'gpt-6.1-sol', harness: 'none'}, catalog), []);
});

test('Cursor and Grok absent from the stand are identified separately', () => {
  const row = {declaredAgent: 'cursor', model: 'grok-4.7-high', harness: 'none'};
  assert.deepEqual(outsideCatalog(row, catalog), ['агент', 'модель']);
  assert.match(catalogNotice(row, catalog), /происхождение сборки не подтверждено/);
});

test('a model must belong to the declared agent, even if another offers it', () => {
  assert.deepEqual(outsideCatalog({declaredAgent: 'codex', model: 'claude-opus', harness: 'none'}, catalog), ['модель']);
});

test('custom harnesses are marked independently of the agent and model', () => {
  assert.deepEqual(outsideCatalog({declaredAgent: 'codex', model: 'gpt-6.1-sol', harness: 'ai-rules-1c-3f909dc'}, catalog), ['харнес']);
});

test('reported run conditions cannot be hidden by different evaluation fields', () => {
  const row = {declaredAgent: 'codex', model: 'gpt-6.1-sol', declaredModel: 'other', harness: 'none', declaredHarness: 'other-harness'};
  assert.deepEqual(outsideCatalog(row, catalog), ['модель', 'харнес']);
  assert.deepEqual(inconsistentConditions(row), ['модель', 'харнес']);
  assert.deepEqual(inconsistentConditions({model: 'gpt-6.1-sol', harness: 'none'}), []);
});

test('missing conditions are not invented or marked as outside the catalog', () => {
  assert.deepEqual(outsideCatalog({}, catalog), []);
  assert.deepEqual(outsideCatalog({agent: 'codex', model: 'gpt-6.1-sol'}, catalog), []);
});

test('missing or malformed catalog leaves conditions unclassified', () => {
  const row = {declaredAgent: 'cursor', model: 'grok', harness: 'custom'};
  assert.equal(validResultCatalog(null), false);
  assert.equal(validResultCatalog({agents: {codex: {models: null}}, harnesses: []}), false);
  assert.deepEqual(outsideCatalog(row, null), []);
  assert.deepEqual(outsideCatalog(row, {agents: {}, harnesses: null}), []);
});
