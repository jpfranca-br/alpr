document.addEventListener('DOMContentLoaded', () => {
    const sortButton = document.getElementById('sorteio-btn');
    const uploadButton = document.getElementById('upload-btn');
    const fileInput = document.getElementById('user-image-input');
    const imageDisplay = document.getElementById('display-image');
    const jsonOutput = document.getElementById('json-output');

    // Random image flow (GET /get_data)
    sortButton.addEventListener('click', async () => {
        try {
            imageDisplay.src = '';
            imageDisplay.alt = 'Processando imagem no servidor...';
            jsonOutput.textContent = 'Aguardando dados da API...';

            const response = await fetch('/get_data');
            if (!response.ok) {
                const errorText = await response.text();
                throw new Error(`HTTP error! Status: ${response.status}\n${errorText}`);
            }
            const data = await response.json();
            imageDisplay.src = data.image_url;
            imageDisplay.alt = `Imagem processada: ${data.image_url}`;
            jsonOutput.textContent = JSON.stringify(data.api_response, null, 2);
        } catch (error) {
            console.error('Erro ao buscar dados:', error);
            jsonOutput.textContent = `Erro ao buscar dados:\n${error}`;
        }
    });

    // Upload button triggers file chooser
    uploadButton.addEventListener('click', () => fileInput.click());

    // When user selects a file, POST it to the server
    fileInput.addEventListener('change', async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;

        try {
            imageDisplay.src = '';
            imageDisplay.alt = 'Enviando imagem e processando no servidor...';
            jsonOutput.textContent = 'Aguardando dados da API...';

            const formData = new FormData();
            formData.append('image', file, file.name);

            const response = await fetch('/process', {
                method: 'POST',
                body: formData
            });

            if (!response.ok) {
                const errorText = await response.text();
                throw new Error(`HTTP error! Status: ${response.status}\n${errorText}`);
            }

            const data = await response.json();
            imageDisplay.src = data.image_url;
            imageDisplay.alt = `Imagem processada: ${data.image_url}`;
            jsonOutput.textContent = JSON.stringify(data.api_response, null, 2);
        } catch (error) {
            console.error('Erro no upload:', error);
            jsonOutput.textContent = `Erro no upload:\n${error}`;
        } finally {
            // reset input so same file can be chosen again later
            fileInput.value = '';
        }
    });
});

// ========================= Magnifier (unchanged) =========================
document.addEventListener('DOMContentLoaded', () => {
  const image = document.getElementById('display-image');
  const container = document.querySelector('.img-container');
  if (!container) return;

  const magnifier = document.createElement('div');
  magnifier.id = 'magnifier';
  magnifier.style.display = 'block';
  magnifier.style.pointerEvents = 'none';
  const magnifiedImg = document.createElement('img');
  magnifier.appendChild(magnifiedImg);
  container.appendChild(magnifier);

  const zoom = 2;

  let rect, containerRect, offsetInContainerX, offsetInContainerY, scaleX, scaleY;

  function recalcGeometry() {
    rect = image.getBoundingClientRect();
    containerRect = container.getBoundingClientRect();
    scaleX = image.naturalWidth / rect.width;
    scaleY = image.naturalHeight / rect.height;
    offsetInContainerX = rect.left - containerRect.left;
    offsetInContainerY = rect.top  - containerRect.top;
    magnifiedImg.src = image.src;
    magnifiedImg.style.width  = `${image.naturalWidth  * zoom}px`;
    magnifiedImg.style.height = `${image.naturalHeight * zoom}px`;
  }

  function moveMagnifier(eLike) {
    if (!rect?.width || !image.naturalWidth) return;
    const xDisplay = eLike.clientX - rect.left;
    const yDisplay = eLike.clientY - rect.top;
    const xClamped = Math.max(0, Math.min(xDisplay, rect.width));
    const yClamped = Math.max(0, Math.min(yDisplay, rect.height));
    const xNatural = xClamped * scaleX;
    const yNatural = yClamped * scaleY;
    const lensW = magnifier.offsetWidth;
    const lensH = magnifier.offsetHeight;
    magnifier.style.left = `${offsetInContainerX + xClamped - lensW / 2}px`;
    magnifier.style.top  = `${offsetInContainerY + yClamped - lensH / 2}px`;
    magnifiedImg.style.left = `-${xNatural * zoom - lensW / 2}px`;
    magnifiedImg.style.top  = `-${yNatural * zoom - lensH / 2}px`;
  }

  image.addEventListener('load', recalcGeometry);
  window.addEventListener('resize', recalcGeometry);
  window.addEventListener('scroll', recalcGeometry, true);
  image.addEventListener('mousemove', moveMagnifier);
  image.addEventListener('touchmove', (e) => {
    e.preventDefault();
    const t = e.touches[0];
    moveMagnifier(t);
  }, { passive: false });

  if (image.complete && image.naturalWidth) recalcGeometry();
});
