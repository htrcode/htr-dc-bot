import assert from 'node:assert/strict';
import test from 'node:test';
import { UserError } from '../src/lib/errors.js';
import { makeService, seedFlow } from './helpers.js';

test('create, read, update and delete an embed', (t) => {
  const { db, service } = makeService();
  t.after(() => db.close());

  const embed = service.createEmbed('g1', {
    name: 'VPS',
    title: 'VPS Hosting',
    description: 'Choose a plan',
    color: 'blurple',
    footer: 'Footer',
  });
  assert.equal(embed.name, 'vps');
  assert.equal(embed.color, 0x5865f2);
  assert.throws(
    () => service.createEmbed('g1', { name: 'vps', title: 'x', description: 'y' }),
    /already exists/,
  );

  const updated = service.updateEmbed('g1', embed.id, {
    title: 'New title',
    description: 'none',
    footer: 'none',
  });
  assert.equal(updated.title, 'New title');
  assert.equal(updated.description, null);
  assert.equal(updated.footer, null);
  assert.throws(() => service.updateEmbed('g1', embed.id, {}), UserError);

  assert.equal(service.getEmbedById('g2', embed.id), null);
  service.setPublished(embed.id, 'c1', 'm1');
  assert.equal(service.getEmbedById('g1', embed.id).published_message_id, 'm1');
  service.clearPublished(embed.id);
  assert.equal(service.getEmbedById('g1', embed.id).published_channel_id, null);

  service.deleteEmbed('g1', embed.id);
  assert.equal(service.getEmbedById('g1', embed.id), null);
});

test('buttons, options and plans persist with their hierarchy', (t) => {
  const { db, service } = makeService();
  t.after(() => db.close());
  const { embed, button, option, plan } = seedFlow(service);

  assert.equal(service.listButtons(embed.id).length, 1);
  assert.equal(service.listOptions(button.id).length, 1);
  assert.equal(service.listPlans(option.id).length, 1);
  assert.equal(service.getPlan(embed.id, button.id, option.id, plan.id).name, 'Starter');
  assert.equal(service.getPlan(embed.id, button.id, 999, plan.id), null);
  assert.deepEqual(service.getStructureSummary(embed.id), {
    buttons: 1,
    options: 1,
    plans: 1,
    buttonsWithoutOptions: 0,
    optionsWithoutPlans: 0,
  });

  const updatedPlan = service.updatePlan(embed.id, button.id, option.id, plan.id, {
    ram: '8 GB',
    cpu: 'none',
    features: 'one\\ntwo',
  });
  assert.equal(updatedPlan.ram, '8 GB');
  assert.equal(updatedPlan.cpu, null);
  assert.equal(updatedPlan.features, 'one\ntwo');

  const updatedButton = service.updateButton(embed.id, button.id, {
    label: 'Game Servers',
    emoji: '🎮',
    style: 'Success',
  });
  assert.equal(updatedButton.label, 'Game Servers');
  assert.equal(updatedButton.style, 3);

  const updatedOption = service.updateOption(embed.id, button.id, option.id, {
    label: 'EU',
    level3_color: '#00ff00',
  });
  assert.equal(updatedOption.label, 'EU');
  assert.equal(updatedOption.level3_color, 0x00ff00);
});

test('deleting a button cascades to options and plans', (t) => {
  const { db, service } = makeService();
  t.after(() => db.close());
  const { embed, button, option, plan } = seedFlow(service);

  const result = service.deleteButton(embed.id, button.id);
  assert.equal(result.removedOptions, 1);
  assert.equal(result.removedPlans, 1);
  assert.equal(service.getButton(embed.id, button.id), null);
  assert.equal(service.getOption(embed.id, button.id, option.id), null);
  assert.equal(service.getPlan(embed.id, button.id, option.id, plan.id), null);
});

test('plan features must fit in one Discord field after bullets are added', (t) => {
  const { db, service } = makeService();
  t.after(() => db.close());
  const { embed, button, option } = seedFlow(service);
  const features = Array.from({ length: 400 }, () => 'a').join('\n');
  assert.throws(
    () => service.addPlan(embed.id, button.id, option.id, {
      name: 'Too long',
      price: '$1/mo',
      features,
    }),
    /1024 characters/,
  );
});

test('Discord component limits are enforced', (t) => {
  const { db, service } = makeService();
  t.after(() => db.close());
  const embed = service.createEmbed('g1', {
    name: 'limits',
    title: 'Limits',
    description: 'Testing limits',
  });

  for (let index = 0; index < 25; index += 1) {
    service.addButton(embed.id, {
      label: `Button ${index + 1}`,
      level2_title: `Level 2 ${index + 1}`,
      level2_description: 'Pick one',
    });
  }
  assert.throws(
    () => service.addButton(embed.id, { label: 'Too many', level2_title: 'x', level2_description: 'y' }),
    /25 main buttons/,
  );

  const button = service.listButtons(embed.id)[0];
  for (let index = 0; index < 24; index += 1) {
    service.addOption(embed.id, button.id, {
      label: `Option ${index + 1}`,
      level3_title: `Level 3 ${index + 1}`,
      level3_description: 'Pick one',
    });
  }
  assert.throws(
    () => service.addOption(embed.id, button.id, { label: 'Too many', level3_title: 'x', level3_description: 'y' }),
    /24 options/,
  );

  const option = service.listOptions(button.id)[0];
  for (let index = 0; index < 24; index += 1) {
    service.addPlan(embed.id, button.id, option.id, { name: `Plan ${index + 1}`, price: '$1/mo' });
  }
  assert.throws(
    () => service.addPlan(embed.id, button.id, option.id, { name: 'Too many', price: '$1/mo' }),
    /24 plans/,
  );
});
