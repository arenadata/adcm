import {
  isMappingLayersV2Enabled,
  MAPPING_LAYERS_V2_FORCE_TRUE_MIGRATION_KEY,
  MAPPING_LAYERS_V2_STORAGE_KEY,
} from './isMappingLayersV2Enabled';

const createMemoryStorage = (initial: Record<string, string | null> = {}) => {
  const data: Record<string, string | null> = { ...initial };
  return {
    getItem: (key: string) => data[key] ?? null,
    setItem: (key: string, value: string) => {
      data[key] = value;
    },
    data,
  };
};

describe('isMappingLayersV2Enabled', () => {
  test('query 1 wins over storage false', () => {
    const storage = createMemoryStorage({ [MAPPING_LAYERS_V2_STORAGE_KEY]: 'false' });
    expect(isMappingLayersV2Enabled('?mappingLayers=1', storage)).toBe(true);
  });

  test('query 0 wins over storage true', () => {
    const storage = createMemoryStorage({ [MAPPING_LAYERS_V2_STORAGE_KEY]: 'true' });
    expect(isMappingLayersV2Enabled('?mappingLayers=0', storage)).toBe(false);
  });

  test('no query uses storage after migration', () => {
    const storage = createMemoryStorage({
      [MAPPING_LAYERS_V2_STORAGE_KEY]: 'true',
      [MAPPING_LAYERS_V2_FORCE_TRUE_MIGRATION_KEY]: '1',
    });
    expect(isMappingLayersV2Enabled('', storage)).toBe(true);
  });

  test('default true when storage empty', () => {
    const storage = createMemoryStorage();
    expect(isMappingLayersV2Enabled('', storage)).toBe(true);
    expect(storage.data[MAPPING_LAYERS_V2_STORAGE_KEY]).toBe('true');
    expect(storage.data[MAPPING_LAYERS_V2_FORCE_TRUE_MIGRATION_KEY]).toBe('1');
  });

  test('migrates stored false to true once', () => {
    const storage = createMemoryStorage({ [MAPPING_LAYERS_V2_STORAGE_KEY]: 'false' });
    expect(isMappingLayersV2Enabled('', storage)).toBe(true);
    expect(storage.data[MAPPING_LAYERS_V2_STORAGE_KEY]).toBe('true');
    expect(storage.data[MAPPING_LAYERS_V2_FORCE_TRUE_MIGRATION_KEY]).toBe('1');
  });

  test('after migration, explicit storage false is kept', () => {
    const storage = createMemoryStorage({
      [MAPPING_LAYERS_V2_STORAGE_KEY]: 'false',
      [MAPPING_LAYERS_V2_FORCE_TRUE_MIGRATION_KEY]: '1',
    });
    expect(isMappingLayersV2Enabled('', storage)).toBe(false);
  });
});
