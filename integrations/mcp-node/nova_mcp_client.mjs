import { readFile } from 'node:fs/promises';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..', '..');
const configPath = resolve(root, 'integrations', 'mcp_servers.json');

async function main() {
  const [serverId, action, toolName, rawArgs] = process.argv.slice(2);
  if (!serverId || !['list', 'call'].includes(action)) throw new Error('Usage: nova_mcp_client.mjs <serverId> <list|call> [toolName] [jsonArgs]');
  const config = JSON.parse(await readFile(configPath, 'utf8'));
  const server = config.servers?.[serverId];
  if (!server) throw new Error(`Unknown MCP integration: ${serverId}`);
  if (!server.enabled) throw new Error(`MCP integration '${serverId}' is disabled in integrations/mcp_servers.json.`);
  if (!server.command) throw new Error(`MCP launcher for '${serverId}' is not configured.`);
  const cwd = resolve(root, server.cwd || '.');
  if (!cwd.startsWith(root)) throw new Error('MCP working directory must remain inside the NOVA project.');
  const transport = new StdioClientTransport({
    command: server.command,
    args: server.args || [],
    cwd,
    env: { ...process.env, ...(server.env || {}) },
    stderr: 'pipe'
  });
  const client = new Client({ name: 'nova-integrations', version: '0.1.0' }, { capabilities: {} });
  try {
    await client.connect(transport);
    if (action === 'list') {
      const result = await client.listTools();
      const allowed = new Set(server.allowed_tools || []);
      const tools = (result.tools || []).map(t => ({ name: t.name, description: t.description, inputSchema: t.inputSchema, allowed: allowed.has(t.name) }));
      process.stdout.write(JSON.stringify({ server: serverId, tools }, null, 2));
      return;
    }
    if (!toolName) throw new Error('Tool name is required.');
    if (!(server.allowed_tools || []).includes(toolName)) throw new Error(`Tool '${toolName}' is not in the NOVA allowlist for '${serverId}'.`);
    const args = rawArgs ? JSON.parse(rawArgs) : {};
    const result = await client.callTool({ name: toolName, arguments: args });
    process.stdout.write(JSON.stringify({ server: serverId, tool: toolName, result }, null, 2));
  } finally {
    await client.close().catch(() => {});
    await transport.close().catch(() => {});
  }
}

main().catch(error => {
  process.stderr.write((error?.stack || String(error)) + '\n');
  process.exitCode = 1;
});
