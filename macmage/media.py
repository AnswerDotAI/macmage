r"""Photos library access, camera capture, microphone recording/streaming, and Apple speech transcription.

Grant Imp access once with `Imp --grant photos,camera,microphone,speech`. `snap`, `record`, `listen`, and `transcribe` are natively async on the Cocoa run loop (outside the LaunchAgent, run them under `cfloop.run`); `photos` and `save_photo` run blocking PhotoKit calls on a worker thread via `athreaded`. Functions raise `ImpError` when run outside Imp or without the required grant, `RuntimeError` when capture or recognition fails, and `ValueError` for unknown asset IDs.
"""
# - order: 7
# - title: Photos, camera, and audio

import asyncio, tempfile

from fastcore.utils import *
from fastcore.aio import athreaded
from Foundation import NSObject  # raw: delegate subclasses come from unswept NSObject
from fastcocoa import Sig, camera, chk, nsurl, sortd, topy, wait_cb
from fastcocoa.avfoundation import (AVAudioConverter, AVAudioEngine, AVAudioFormat, AVAudioPCMBuffer, AVAudioPCMFormatInt16,
    AVAudioRecorder, AVCapturePhotoSettings, AVFormatIDKey, AVNumberOfChannelsKey, AVSampleRateKey)
from fastcocoa.foundation import NSOperationQueue
from fastcocoa.photos import PHAsset, PHImageManager, PHImageRequestOptionsVersionOriginal
from fastcocoa.speech import SFSpeechRecognizer, SFSpeechURLRecognitionRequest

from .imp import need, aneed

__all__ = ['photos', 'save_photo', 'snap', 'record', 'listen', 'transcribe']


def _phdict(a):
    d = dict(id=a.localIdentifier, created=a.creationDate, w=a.pixelWidth, h=a.pixelHeight, video=a.mediaType==2, favorite=a.favorite)
    if a.location is not None: d['lat'],d['lon'] = a.location.coordinate
    return d


@athreaded
def photos(
    n:int=10, # Maximum number of assets to return, newest first
)->list[dict]: # Asset metadata dicts with keys `id`, `created`, `w`, `h`, `video`, `favorite`, and optional `lat`/`lon`
    "Return metadata for the newest `n` Photos library assets (`photos` grant)."
    need('photos')
    return PHAsset.fetchAssets(sortDescriptors=sortd('-creationDate'), fetchLimit=n).map(_phdict)


@athreaded
def save_photo(
    id:str, # Asset `id` from `photos`
    path, # Destination path for the original image bytes
)->Path: # Written destination path
    "Export a photo library asset's original image data to `path` (`photos` grant)."
    need('photos')
    a = req(first(PHAsset.fetchAssets(localIdentifiers=[id], options=None)), f'no asset {id}')
    data = req(wait_cb(PHImageManager.default().requestImageDataAndOrientation, for_=a, networkAccessAllowed=True,
        version=PHImageRequestOptionsVersionOriginal, resultHandler=...)[0], f'no data for {id}', RuntimeError)
    path = Path(path)
    path.write_bytes(data)
    return path


# `Imp --snap` remains as the sample bytes-over-stdout Swift verb; python captures in-process.
class _SnapDelegate(NSObject):
    def captureOutput_didFinishProcessingPhoto_error_(self, o, photo, error):
        self.data = photo.fileDataRepresentation()
        self.sig.set()


async def snap(
    path=None, # Output `.jpg` path (a temporary file when `None`)
)->Path: # Path to the captured JPEG image
    "Capture a still photo from the default camera after a 1-second exposure settle (`camera` grant)."
    await aneed('camera')
    path = Path(path or tempfile.mktemp(suffix='.jpg'))
    with camera() as outp:
        await asyncio.sleep(1.0)  # the first frames are dark while exposure settles
        d = _SnapDelegate()
        d.data, d.sig = None, Sig()
        outp.capturePhoto(settings=AVCapturePhotoSettings.photoSettings(), delegate=d)
        await d.sig.wait(10)
    path.write_bytes(bytes(req(d.data, 'no photo data', RuntimeError)))
    return path


async def record(
    secs:float=5, # Recording duration in seconds
    path=None, # Output `.m4a` path (a temporary file when `None`)
)->Path: # Path to the recorded `.m4a` audio file
    "Record mono AAC audio from the default microphone for `secs` seconds (`microphone` grant)."
    await aneed('microphone')
    path = Path(path or tempfile.mktemp(suffix='.m4a'))
    settings = {AVFormatIDKey: int.from_bytes(b'aac ', 'big'), AVSampleRateKey: 44100.0, AVNumberOfChannelsKey: 1}
    rec = AVAudioRecorder(URL=nsurl(path), settings=settings)
    rec.record()
    try: await asyncio.sleep(secs)
    finally: rec.stop()
    return path


async def listen(
    sr:int=24000, # Output sample rate in Hz
    timeout:float=2, # Seconds without audio before raising `TimeoutError`
): # Async generator yielding mono 16-bit little-endian PCM `bytes` chunks until closed
    "Stream mono 16-bit little-endian PCM chunks from the default microphone until closed (`microphone` grant)."
    await aneed('microphone')
    eng = AVAudioEngine()
    inp = eng.inputNode
    infmt = inp.outputFormatForBus(0)
    outfmt = AVAudioFormat(commonFormat=AVAudioPCMFormatInt16, sampleRate=float(sr), channels=1, interleaved=True)
    conv = AVAudioConverter(fromFormat=infmt, toFormat=outfmt)
    q,loop = asyncio.Queue(),asyncio.get_running_loop()
    def tap(buf, when):  # runs on Core Audio's thread; the queue put is the only loop crossing
        out = AVAudioPCMBuffer(PCMFormat=outfmt, frameCapacity=int(buf.frameLength*sr/infmt.sampleRate)+16)
        feed = iter([(buf, 0)])  # HaveData once, then NoDataNow: one tap buffer per convert call
        conv.convertToBuffer_error_withInputFromBlock_(out, None, lambda n, sts: next(feed, (None, 1)))
        if out.frameLength: loop.call_soon_threadsafe(q.put_nowait, bytes(out.int16ChannelData[0].as_buffer(out.frameLength)))
    inp.installTapOnBus(0, bufferSize=4096, format=infmt, block=tap)
    chk(eng.startAndReturnError_(None))
    try:
        while True: yield await asyncio.wait_for(q.get(), timeout)
    finally:
        inp.removeTapOnBus(0)
        eng.stop()

async def transcribe(
    path, # Audio file path (any format AVFoundation reads, e.g. `.m4a`, `.aiff`)
    timeout:float=60, # Maximum seconds to wait for the final transcription result
)->str: # Transcribed text
    "Transcribe speech in `path` using Apple's on-device or system speech recognizer (`speech` grant)."
    await aneed('speech')
    rec = SFSpeechRecognizer()
    rec.queue = NSOperationQueue()  # keep handlers off the main queue
    sreq = SFSpeechURLRecognitionRequest(URL=nsurl(path))
    got, sig = {}, Sig()
    def cb(res, err):
        res = topy(res)  # a raw block callback is the one path that doesn't cross the bridge: sweep it ourselves
        if res is not None and res.final:
            got['text'] = res.bestTranscription.formattedString
            sig.set()
        elif err is not None:
            got.setdefault('err', err)
            sig.set()
    rec.recognitionTask(request=sreq, resultHandler=cb)
    await sig.wait(timeout)
    if 'text' not in got: raise RuntimeError(str(got['err']))
    return got['text']
