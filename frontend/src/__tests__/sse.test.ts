import { describe, expect, it } from 'vitest';
import { parseSseChunk } from '../api/agent';

describe('parseSseChunk', () => {
  it('parses complete events and leaves no remainder', () => {
    const { events, rest } = parseSseChunk(
      'event: tool_status\ndata: {"id":"t1","tool":"search_insurance_products","label":"Searching…","state":"running"}\n\n' +
        'event: done\ndata: {}\n\n',
    );
    expect(events.map((e) => e.event)).toEqual(['tool_status', 'done']);
    expect(events[0].data).toMatchObject({ id: 't1', state: 'running' });
    expect(rest).toBe('');
  });

  it('keeps an unfinished event as the remainder so it can be completed by the next chunk', () => {
    const first = parseSseChunk('event: message\ndata: {"id":"m1","content":"Hel');
    expect(first.events).toEqual([]);
    const second = parseSseChunk(`${first.rest}lo"}\n\n`);
    expect(second.events).toHaveLength(1);
    expect(second.events[0].data).toMatchObject({ id: 'm1', content: 'Hello' });
  });

  it('handles CRLF line endings', () => {
    const { events } = parseSseChunk('event: done\r\ndata: {}\r\n\r\n');
    expect(events).toHaveLength(1);
    expect(events[0].event).toBe('done');
  });

  it('ignores comment keep-alives and malformed data without dropping later events', () => {
    const { events } = parseSseChunk(': keep-alive\n\nevent: message\ndata: {not json}\n\nevent: done\ndata: {}\n\n');
    expect(events.map((e) => e.event)).toEqual(['done']);
  });

  it('joins multi-line data fields', () => {
    const { events } = parseSseChunk('event: error\ndata: {"code":"X",\ndata: "message":"boom"}\n\n');
    expect(events[0].data).toEqual({ code: 'X', message: 'boom' });
  });
});
