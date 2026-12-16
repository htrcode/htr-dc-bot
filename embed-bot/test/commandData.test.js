import assert from 'node:assert/strict';
import test from 'node:test';
import { PermissionFlagsBits } from 'discord.js';
import { buildCommandData } from '../src/commands/embed.js';

const data = buildCommandData().toJSON();

function allSubcommands() {
  const result = [];
  for (const option of data.options) {
    if (option.type === 1) result.push({ ...option, qualifiedName: option.name });
    if (option.type === 2) {
      for (const subcommand of option.options) {
        result.push({ ...subcommand, qualifiedName: `${option.name}:${subcommand.name}` });
      }
    }
  }
  return result;
}

test('command is administrator-only and server-only', () => {
  assert.equal(data.name, 'embed');
  assert.equal(data.default_member_permissions, String(PermissionFlagsBits.Administrator));
  assert.equal(data.dm_permission, false);
});

test('all subcommands and options stay within Discord limits', () => {
  assert.ok(data.description.length <= 100);
  assert.ok(data.options.length <= 25);
  const names = new Set();
  for (const subcommand of allSubcommands()) {
    assert.ok(subcommand.description.length <= 100, subcommand.qualifiedName);
    assert.ok(subcommand.options.length <= 25, subcommand.qualifiedName);
    assert.equal(names.has(subcommand.qualifiedName), false, `duplicate ${subcommand.qualifiedName}`);
    names.add(subcommand.qualifiedName);

    let sawOptional = false;
    const optionNames = new Set();
    for (const option of subcommand.options) {
      assert.ok(option.description.length <= 100, `${subcommand.qualifiedName}.${option.name}`);
      assert.equal(optionNames.has(option.name), false, `${subcommand.qualifiedName}.${option.name}`);
      optionNames.add(option.name);
      if (option.required) {
        assert.equal(sawOptional, false, `${subcommand.qualifiedName}.${option.name} required after optional`);
      } else {
        sawOptional = true;
      }
    }
  }
});

test('the expected command tree is present', () => {
  const top = data.options.map((option) => option.name);
  assert.deepEqual(top, [
    'create', 'edit', 'delete', 'list', 'preview', 'publish', 'help',
    'ticket', 'button', 'option', 'plan',
  ]);
  const groups = Object.fromEntries(
    data.options
      .filter((option) => option.type === 2)
      .map((group) => [group.name, group.options.map((sub) => sub.name)]),
  );
  assert.deepEqual(groups, {
    ticket: ['set', 'clear'],
    button: ['add', 'edit', 'remove'],
    option: ['add', 'edit', 'remove'],
    plan: ['add', 'edit', 'remove'],
  });
});

test('identifier options come first and use autocomplete', () => {
  const byName = new Map(allSubcommands().map((subcommand) => [subcommand.qualifiedName, subcommand]));
  for (const name of ['edit', 'delete', 'preview', 'publish', 'ticket:set', 'ticket:clear']) {
    const first = byName.get(name).options[0];
    assert.equal(first.name, 'embed', name);
    assert.equal(first.autocomplete, true, name);
  }
  for (const name of ['button:add', 'button:edit', 'button:remove', 'option:add', 'option:edit', 'option:remove', 'plan:add', 'plan:edit', 'plan:remove']) {
    assert.equal(byName.get(name).options[0].name, 'embed', name);
  }
});
