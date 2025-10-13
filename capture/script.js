document.addEventListener('DOMContentLoaded', () => {
    const sortButton = document.getElementById('sorteio-btn');
    const uploadButton = document.getElementById('upload-btn');
    const fileInput = document.getElementById('user-image-input');
    const imageDisplay = document.getElementById('display-image');
    const jsonOutput = document.getElementById('json-output');

    // Camera elements (only present in index2.html)
    const cameraBtn = document.getElementById('camera-btn');
    const cameraModal = document.getElementById('camera-modal');
    const cameraClose = document.getElementById('camera-close');
    const videoElement = document.getElementById('camera-video');
    const captureBtn = document.getElementById('capture-btn');
    const switchCameraBtn = document.getElementById('switch-camera-btn');
    const toggleFlashBtn = document.getElementById('toggle-flash-btn');
    const focusWrapper = document.getElementById('focus-wrapper');
    const focusSlider = document.getElementById('focus-slider');
    const focusAutoBtn = document.getElementById('focus-auto-btn');

    let cameraStream = null;
    let videoTrack = null;
    let currentFacingMode = 'environment';
    let torchEnabled = false;
    let manualFocusSupported = false;

    const captureCanvas = document.createElement('canvas');

    function beginProcessing(altText) {
        if (!imageDisplay || !jsonOutput) return;
        imageDisplay.src = '';
        imageDisplay.alt = altText;
        jsonOutput.textContent = 'Aguardando dados da API...';
    }

    function renderApiResponse(data) {
        if (!imageDisplay || !jsonOutput) return;
        const imageSource = data.image_base64 ?? '';
        imageDisplay.src = imageSource;
        imageDisplay.alt = imageSource ? 'Imagem processada' : 'Imagem indisponível';
        if (data.api_response) {
            jsonOutput.textContent = JSON.stringify(data.api_response, null, 2);
        } else {
            jsonOutput.textContent = JSON.stringify(data, null, 2);
        }
    }

    function displayError(prefix, error) {
        if (!jsonOutput) return;
        console.error(prefix, error);
        const message = error instanceof Error ? error.message : String(error);
        jsonOutput.textContent = `${prefix}:\n${message}`;
    }

    async function submitFormData(formData) {
        const response = await fetch('/api/process', {
            method: 'POST',
            body: formData
        });

        if (!response.ok) {
            const errorText = await response.text();
            throw new Error(`HTTP error! Status: ${response.status}\n${errorText}`);
        }

        return response.json();
    }

    async function uploadBlob(blob, filename) {
        try {
            beginProcessing('Enviando imagem e processando no servidor...');
            const formData = new FormData();
            formData.append('image', blob, filename);
            const data = await submitFormData(formData);
            renderApiResponse(data);
        } catch (error) {
            displayError('Erro no upload', error);
        }
    }

    // Random image flow (GET /get_data)
    if (sortButton) {
        sortButton.addEventListener('click', async () => {
            try {
                beginProcessing('Processando imagem no servidor...');
                const response = await fetch('/api/random');
                if (!response.ok) {
                    const errorText = await response.text();
                    throw new Error(`HTTP error! Status: ${response.status}\n${errorText}`);
                }
                const data = await response.json();
                renderApiResponse(data);
            } catch (error) {
                displayError('Erro ao buscar dados', error);
            }
        });
    }

    // Upload button triggers file chooser
    if (uploadButton && fileInput) {
        uploadButton.addEventListener('click', () => fileInput.click());

        // When user selects a file, POST it to the server
        fileInput.addEventListener('change', async (e) => {
            const file = e.target.files?.[0];
            if (!file) return;

            await uploadBlob(file, file.name);
            fileInput.value = '';
        });
    }

    function stopCameraStream() {
        if (cameraStream) {
            cameraStream.getTracks().forEach((track) => track.stop());
        }
        cameraStream = null;
        videoTrack = null;
        torchEnabled = false;
        manualFocusSupported = false;
        if (toggleFlashBtn) {
            toggleFlashBtn.textContent = 'Flash não disponível';
            toggleFlashBtn.disabled = true;
        }
        if (focusWrapper) {
            focusWrapper.hidden = true;
        }
        if (focusAutoBtn) {
            focusAutoBtn.disabled = true;
        }
        if (videoElement) {
            videoElement.srcObject = null;
        }
    }

    function updateTorchButton() {
        if (!toggleFlashBtn) return;
        toggleFlashBtn.textContent = torchEnabled ? 'Flash ligado' : 'Flash desligado';
    }

    async function prepareCameraControls() {
        if (!videoTrack) return;
        const capabilities = videoTrack.getCapabilities ? videoTrack.getCapabilities() : {};
        const settings = videoTrack.getSettings ? videoTrack.getSettings() : {};

        if (toggleFlashBtn) {
            if (capabilities.torch) {
                toggleFlashBtn.disabled = false;
                updateTorchButton();
            } else {
                toggleFlashBtn.disabled = true;
                toggleFlashBtn.textContent = 'Flash não disponível';
            }
        }

        manualFocusSupported = false;
        if (focusWrapper && focusSlider) {
            const hasManual = Array.isArray(capabilities.focusMode) && capabilities.focusMode.includes('manual');
            const distance = capabilities.focusDistance;
            if (hasManual && distance) {
                manualFocusSupported = true;
                focusWrapper.hidden = false;
                const min = distance.min ?? 0;
                const max = distance.max ?? 1;
                const step = distance.step ?? 0.01;
                focusSlider.min = min;
                focusSlider.max = max;
                focusSlider.step = step;
                const current = settings.focusDistance ?? (min + max) / 2;
                focusSlider.value = current;
            } else {
                focusWrapper.hidden = true;
            }
        }

        if (focusAutoBtn) {
            const focusModes = Array.isArray(capabilities.focusMode) ? capabilities.focusMode : [];
            const autoSupported = focusModes.includes('continuous') || focusModes.includes('auto');
            focusAutoBtn.disabled = !autoSupported;
            focusAutoBtn.textContent = autoSupported ? 'Foco automático' : 'Auto não suportado';
        }
    }

    async function startCamera(fallbackTried = false) {
        if (!navigator.mediaDevices?.getUserMedia || !cameraModal || !videoElement) {
            return;
        }

        try {
            stopCameraStream();
            const constraints = {
                audio: false,
                video: {
                    width: { ideal: 1280 },
                    height: { ideal: 720 },
                    facingMode: { ideal: currentFacingMode }
                }
            };

            cameraStream = await navigator.mediaDevices.getUserMedia(constraints);
            if (!cameraStream) {
                throw new Error('Stream da câmera não está disponível.');
            }
            videoElement.srcObject = cameraStream;
            await videoElement.play();
            videoTrack = cameraStream.getVideoTracks()[0];
            await prepareCameraControls();
        } catch (error) {
            if (!fallbackTried && currentFacingMode === 'environment') {
                currentFacingMode = 'user';
                await startCamera(true);
                return;
            }
            stopCameraStream();
            displayError('Não foi possível acessar a câmera', error);
        }
    }

    function openCameraModal() {
        if (!cameraModal) return;
        cameraModal.classList.add('active');
        cameraModal.setAttribute('aria-hidden', 'false');
        startCamera();
    }

    function closeCameraModal() {
        if (!cameraModal) return;
        cameraModal.classList.remove('active');
        cameraModal.setAttribute('aria-hidden', 'true');
        stopCameraStream();
    }

    async function toggleTorch() {
        if (!videoTrack) return;
        torchEnabled = !torchEnabled;
        try {
            await videoTrack.applyConstraints({ advanced: [{ torch: torchEnabled }] });
        } catch (error) {
            torchEnabled = !torchEnabled;
            displayError('Não foi possível alterar o flash', error);
        } finally {
            updateTorchButton();
        }
    }

    async function applyManualFocus(value) {
        if (!videoTrack || !manualFocusSupported) return;
        try {
            await videoTrack.applyConstraints({ advanced: [{ focusMode: 'manual', focusDistance: value }] });
        } catch (error) {
            displayError('Não foi possível ajustar o foco', error);
        }
    }

    async function setAutoFocus() {
        if (!videoTrack) return;
        try {
            await videoTrack.applyConstraints({ advanced: [{ focusMode: 'continuous' }] });
        } catch (error) {
            try {
                await videoTrack.applyConstraints({ focusMode: 'auto' });
            } catch (innerError) {
                displayError('Não foi possível definir foco automático', innerError);
                return;
            }
        }
    }

    async function captureFromCamera() {
        if (!videoElement || videoElement.readyState < 2) {
            displayError('Câmera não pronta', 'Aguarde o vídeo iniciar antes de capturar.');
            return;
        }

        captureCanvas.width = videoElement.videoWidth || 1280;
        captureCanvas.height = videoElement.videoHeight || 720;
        const context = captureCanvas.getContext('2d');
        if (!context) {
            displayError('Erro na captura', 'Não foi possível preparar o canvas.');
            return;
        }
        context.drawImage(videoElement, 0, 0, captureCanvas.width, captureCanvas.height);

        const blob = await new Promise((resolve) => captureCanvas.toBlob(resolve, 'image/jpeg', 0.95));
        closeCameraModal();
        if (!blob) {
            displayError('Erro na captura', 'Não foi possível capturar a imagem.');
            return;
        }
        await uploadBlob(blob, `captura-${Date.now()}.jpg`);
    }

    if (cameraBtn) {
        if (!navigator.mediaDevices?.getUserMedia) {
            cameraBtn.disabled = true;
            cameraBtn.textContent = 'Captura não suportada';
        } else {
            cameraBtn.addEventListener('click', openCameraModal);
        }
    }

    if (cameraModal) {
        cameraModal.addEventListener('click', (event) => {
            if (event.target === cameraModal) {
                closeCameraModal();
            }
        });
    }

    if (cameraClose) {
        cameraClose.addEventListener('click', closeCameraModal);
    }

    if (captureBtn) {
        captureBtn.addEventListener('click', () => {
            captureFromCamera().catch((error) => displayError('Erro na captura', error));
        });
    }

    if (switchCameraBtn) {
        switchCameraBtn.addEventListener('click', () => {
            currentFacingMode = currentFacingMode === 'environment' ? 'user' : 'environment';
            startCamera();
        });
    }

    if (toggleFlashBtn) {
        toggleFlashBtn.disabled = true;
        toggleFlashBtn.addEventListener('click', () => {
            toggleTorch().catch((error) => displayError('Erro ao alternar flash', error));
        });
    }

    if (focusSlider) {
        focusSlider.addEventListener('input', (event) => {
            const value = Number(event.target.value);
            applyManualFocus(value);
        });
    }

    if (focusAutoBtn) {
        focusAutoBtn.disabled = true;
        focusAutoBtn.addEventListener('click', () => {
            setAutoFocus().catch((error) => displayError('Erro ao definir foco automático', error));
        });
    }

    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && cameraModal?.classList.contains('active')) {
            closeCameraModal();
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
