const lintCheck = (filenames) => {
  const preparedFilenames = filenames.map((filename) => `"${filename}"`).join(' ');
  // lint-staged runs commands without a shell, so `&&` in one string would reach biome as an argument
  return ['yarn biome-check --staged', `yarn oxlint-check ${preparedFilenames}`];
}

export default {
  '*.(js|jsx|ts|tsx)': async (filenames) => {
    // Run the whole check
    if (filenames.length > 10) {
      return 'yarn lint';
    }

    return lintCheck(filenames);
  },
};
