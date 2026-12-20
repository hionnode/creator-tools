let fontsLoaded = false;
let fontsPromise: Promise<void> | null = null;

export function loadFonts(): Promise<void> {
  if (fontsLoaded) return Promise.resolve();
  if (fontsPromise) return fontsPromise;

  fontsPromise = Promise.race([
    (async () => {
      const font = new FontFace('Caveat', 'url(/fonts/Caveat.woff2)', {
        weight: '400 700',
        style: 'normal',
        display: 'swap',
      });
      const loaded = await font.load();
      document.fonts.add(loaded);
      fontsLoaded = true;
    })(),
    new Promise<void>((resolve) =>
      setTimeout(() => {
        if (!fontsLoaded) {
          console.warn('Font loading timed out after 3s, proceeding without Caveat');
          fontsLoaded = true;
        }
        resolve();
      }, 3000),
    ),
  ]);

  return fontsPromise;
}
