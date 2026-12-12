import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:archive/archive.dart';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';
import 'package:share_plus/share_plus.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:video_player/video_player.dart';

void main() {
  runApp(const ToonistaanApp());
}

class ToonistaanApp extends StatelessWidget {
  const ToonistaanApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Toonistaan Studio',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        brightness: Brightness.dark,
        colorSchemeSeed: const Color(0xFFFF6B35),
      ),
      home: const HomeShell(),
    );
  }
}

class HomeShell extends StatefulWidget {
  const HomeShell({super.key});

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _tabIndex = 0;

  // Settings
  final _ownerCtrl = TextEditingController();
  final _repoCtrl = TextEditingController(text: 'toonistaan-mobile-studio');
  final _ghTokenCtrl = TextEditingController();
  final _geminiKeyCtrl = TextEditingController();

  // Story Builder
  final _ideaCtrl = TextEditingController(
    text: 'एक गरीब किसान और जादुई सुनहरी चिड़िया की कहानी',
  );
  final _jsonCtrl = TextEditingController();
  String _aspectRatio = '16:9';
  String _mood = 'mystery';
  int _sceneCount = 4;
  bool _isGeneratingScript = false;
  bool _isTriggeringRender = false;

  // Runs & Video
  List<dynamic> _runs = [];
  bool _loadingRuns = false;
  String _statusMsg = '';
  File? _downloadedVideo;
  VideoPlayerController? _videoCtrl;
  Timer? _pollTimer;

  @override
  void initState() {
    super.initState();
    _loadSettings();
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    _videoCtrl?.dispose();
    _ownerCtrl.dispose();
    _repoCtrl.dispose();
    _ghTokenCtrl.dispose();
    _geminiKeyCtrl.dispose();
    _ideaCtrl.dispose();
    _jsonCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadSettings() async {
    final prefs = await SharedPreferences.getInstance();
    setState(() {
      _ownerCtrl.text = prefs.getString('gh_owner') ?? '';
      _repoCtrl.text = prefs.getString('gh_repo') ?? 'toonistaan-mobile-studio';
      _ghTokenCtrl.text = prefs.getString('gh_token') ?? '';
      _geminiKeyCtrl.text = prefs.getString('gemini_key') ?? '';
    });
    if (_ownerCtrl.text.isNotEmpty && _ghTokenCtrl.text.isNotEmpty) {
      _fetchRuns();
    }
  }

  Future<void> _saveSettings() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('gh_owner', _ownerCtrl.text.trim());
    await prefs.setString('gh_repo', _repoCtrl.text.trim());
    await prefs.setString('gh_token', _ghTokenCtrl.text.trim());
    await prefs.setString('gemini_key', _geminiKeyCtrl.text.trim());
    _showSnack('Settings saved!');
  }

  void _showSnack(String msg) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
  }

  Future<void> _generateScriptWithGemini() async {
    final apiKey = _geminiKeyCtrl.text.trim();
    if (apiKey.isEmpty) {
      _showSnack('पहले Settings में Gemini API Key डालें!');
      setState(() => _tabIndex = 2);
      return;
    }
    setState(() {
      _isGeneratingScript = true;
      _statusMsg = 'Gemini AI से कहानी लिखी जा रही है...';
    });

    final prompt = '''
Write a Hindi cartoon story script in strict JSON format for the topic: "${_ideaCtrl.text.trim()}".
Requirements:
- Exactly $_sceneCount scenes.
- aspect_ratio: "$_aspectRatio"
- music_mood: "$_mood" (choose from happy, mystery, emotional, action)
- Each scene must have:
  - scene_id (integer 1..$_sceneCount)
  - speaker (one of: "narrator", "man", "woman", "child", "elder")
  - narration (natural Hindi dialogue/story line, 1-2 sentences in Devanagari)
  - image_prompt (detailed English 3D Pixar-style cartoon illustration prompt describing the characters, setting, and lighting)
  - camera (one of: "zoom_in", "zoom_out", "pan_left", "pan_right")

Return ONLY valid raw JSON with keys: title, aspect_ratio, music_mood, scenes. Do not include markdown fences.
''';

    try {
      final uri = Uri.parse(
        'https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key=$apiKey',
      );
      final resp = await http.post(
        uri,
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'contents': [
            {
              'parts': [
                {'text': prompt}
              ]
            }
          ],
          'generationConfig': {'responseMimeType': 'application/json'}
        }),
      );

      if (resp.statusCode == 200) {
        final data = jsonDecode(resp.body);
        String text = data['candidates'][0]['content']['parts'][0]['text'];
        text = text.replaceAll('```json', '').replaceAll('```', '').trim();
        final parsed = jsonDecode(text);
        setState(() {
          _jsonCtrl.text = const JsonEncoder.withIndent('  ').convert(parsed);
          _statusMsg = 'कहानी तैयार है! अब Render शुरू करें।';
        });
      } else {
        _showSnack('Gemini Error ${resp.statusCode}: ${resp.body}');
      }
    } catch (e) {
      _showSnack('Error: $e');
    } finally {
      setState(() => _isGeneratingScript = false);
    }
  }

  Future<void> _triggerCloudRender() async {
    final owner = _ownerCtrl.text.trim();
    final repo = _repoCtrl.text.trim();
    final token = _ghTokenCtrl.text.trim();
    if (owner.isEmpty || repo.isEmpty || token.isEmpty) {
      _showSnack('पहले Settings में GitHub details भरें!');
      setState(() => _tabIndex = 2);
      return;
    }

    String jsonText = _jsonCtrl.text.trim();
    if (jsonText.isEmpty) {
      _showSnack('पहले कहानी JSON बनाएं या पेस्ट करें!');
      return;
    }

    setState(() {
      _isTriggeringRender = true;
      _statusMsg = 'GitHub Actions क्लाउड रेंडर शुरू किया जा रहा है...';
    });

    try {
      // Validate JSON
      jsonDecode(jsonText);
      final b64 = base64Encode(utf8.encode(jsonText));

      final uri = Uri.parse(
        'https://api.github.com/repos/$owner/$repo/actions/workflows/render_cartoon.yml/dispatches',
      );
      final resp = await http.post(
        uri,
        headers: {
          'Authorization': 'Bearer $token',
          'Accept': 'application/vnd.github+json',
          'X-GitHub-Api-Version': '2022-11-28',
        },
        body: jsonEncode({
          'ref': 'main',
          'inputs': {'episode_json_b64': b64}
        }),
      );

      if (resp.statusCode == 204) {
        _showSnack('क्लाउड रेंडर शुरू हो गया! 2-4 मिनट में वीडियो तैयार होगा।');
        setState(() => _tabIndex = 1);
        await Future.delayed(const Duration(seconds: 3));
        _fetchRuns();
        _startPolling();
      } else {
        _showSnack('GitHub Error ${resp.statusCode}: ${resp.body}');
      }
    } catch (e) {
      _showSnack('Invalid JSON or Network Error: $e');
    } finally {
      setState(() => _isTriggeringRender = false);
    }
  }

  void _startPolling() {
    _pollTimer?.cancel();
    _pollTimer = Timer.periodic(const Duration(seconds: 8), (_) {
      _fetchRuns();
    });
  }

  Future<void> _fetchRuns() async {
    final owner = _ownerCtrl.text.trim();
    final repo = _repoCtrl.text.trim();
    final token = _ghTokenCtrl.text.trim();
    if (owner.isEmpty || repo.isEmpty || token.isEmpty) return;

    setState(() => _loadingRuns = true);
    try {
      final uri = Uri.parse(
        'https://api.github.com/repos/$owner/$repo/actions/workflows/render_cartoon.yml/runs?per_page=10',
      );
      final resp = await http.get(
        uri,
        headers: {
          'Authorization': 'Bearer $token',
          'Accept': 'application/vnd.github+json',
        },
      );
      if (resp.statusCode == 200) {
        final data = jsonDecode(resp.body);
        setState(() => _runs = data['workflow_runs'] ?? []);
      }
    } catch (_) {} finally {
      if (mounted) setState(() => _loadingRuns = false);
    }
  }

  Future<void> _downloadAndPlayArtifact(int runId) async {
    final owner = _ownerCtrl.text.trim();
    final repo = _repoCtrl.text.trim();
    final token = _ghTokenCtrl.text.trim();

    _showSnack('वीडियो डाउनलोड हो रहा है...');
    try {
      final artUri = Uri.parse(
        'https://api.github.com/repos/$owner/$repo/actions/runs/$runId/artifacts',
      );
      final artResp = await http.get(
        artUri,
        headers: {'Authorization': 'Bearer $token'},
      );
      final artifacts = jsonDecode(artResp.body)['artifacts'] as List;
      if (artifacts.isEmpty) {
        _showSnack('कोई वीडियो आर्टिफैक्ट नहीं मिला।');
        return;
      }

      final downloadUrl = artifacts.first['archive_download_url'];
      final zipResp = await http.get(
        Uri.parse(downloadUrl),
        headers: {'Authorization': 'Bearer $token'},
      );

      final archive = ZipDecoder().decodeBytes(zipResp.bodyBytes);
      final dir = await getApplicationDocumentsDirectory();
      final outDir = Directory('${dir.path}/renders');
      if (!outDir.existsSync()) outDir.createSync(recursive: true);

      File? mp4File;
      for (final file in archive) {
        if (file.isFile && file.name.endsWith('.mp4')) {
          final out = File('${outDir.path}/toonistaan_$runId.mp4');
          out.writeAsBytesSync(file.content as List<int>);
          mp4File = out;
        }
      }

      if (mp4File != null) {
        _videoCtrl?.dispose();
        final ctrl = VideoPlayerController.file(mp4File);
        await ctrl.initialize();
        setState(() {
          _downloadedVideo = mp4File;
          _videoCtrl = ctrl;
        });
        ctrl.play();
        _showSnack('वीडियो डाउनलोड और तैयार है!');
      }
    } catch (e) {
      _showSnack('Download error: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final pages = [
      _buildCreateTab(),
      _buildRendersTab(),
      _buildSettingsTab(),
    ];

    return Scaffold(
      appBar: AppBar(
        title: const Text('Toonistaan Mobile Studio'),
        centerTitle: false,
        actions: [
          if (_tabIndex == 1)
            IconButton(
              onPressed: _fetchRuns,
              icon: const Icon(Icons.refresh),
            ),
        ],
      ),
      body: pages[_tabIndex],
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tabIndex,
        onDestinationSelected: (i) => setState(() => _tabIndex = i),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.auto_stories), label: 'बनाएं'),
          NavigationDestination(icon: Icon(Icons.video_library), label: 'वीडियो'),
          NavigationDestination(icon: Icon(Icons.settings), label: 'सेटिंग्स'),
        ],
      ),
    );
  }

  Widget _buildCreateTab() {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        TextField(
          controller: _ideaCtrl,
          maxLines: 2,
          decoration: const InputDecoration(
            labelText: 'कहानी का विषय / आइडिया (Topic)',
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 12),
        Row(
          children: [
            Expanded(
              child: DropdownButtonFormField<String>(
                value: _aspectRatio,
                decoration: const InputDecoration(
                  labelText: 'Format',
                  border: OutlineInputBorder(),
                ),
                items: const [
                  DropdownMenuItem(value: '16:9', child: Text('YouTube (16:9)')),
                  DropdownMenuItem(value: '9:16', child: Text('Shorts (9:16)')),
                ],
                onChanged: (v) => setState(() => _aspectRatio = v ?? '16:9'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: DropdownButtonFormField<String>(
                value: _mood,
                decoration: const InputDecoration(
                  labelText: 'Music Mood',
                  border: OutlineInputBorder(),
                ),
                items: const [
                  DropdownMenuItem(value: 'mystery', child: Text('Mystery')),
                  DropdownMenuItem(value: 'happy', child: Text('Happy')),
                  DropdownMenuItem(value: 'emotional', child: Text('Emotional')),
                  DropdownMenuItem(value: 'action', child: Text('Action')),
                ],
                onChanged: (v) => setState(() => _mood = v ?? 'mystery'),
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        Row(
          children: [
            Text('सीन की संख्या: $_sceneCount'),
            Expanded(
              child: Slider(
                value: _sceneCount.toDouble(),
                min: 3,
                max: 8,
                divisions: 5,
                label: '$_sceneCount',
                onChanged: (v) => setState(() => _sceneCount = v.round()),
              ),
            ),
          ],
        ),
        FilledButton.icon(
          onPressed: _isGeneratingScript ? null : _generateScriptWithGemini,
          icon: _isGeneratingScript
              ? const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : const Icon(Icons.auto_awesome),
          label: const Text('1. AI से पूरी कहानी लिखें (Gemini Free)'),
        ),
        if (_statusMsg.isNotEmpty) ...[
          const SizedBox(height: 8),
          Text(_statusMsg, style: const TextStyle(color: Colors.amber)),
        ],
        const SizedBox(height: 12),
        TextField(
          controller: _jsonCtrl,
          maxLines: 9,
          style: const TextStyle(fontSize: 12, fontFamily: 'monospace'),
          decoration: const InputDecoration(
            labelText: 'Episode JSON (आप यहाँ एडिट भी कर सकते हैं)',
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 12),
        FilledButton.tonalIcon(
          onPressed: _isTriggeringRender ? null : _triggerCloudRender,
          icon: const Icon(Icons.movie_creation),
          label: const Text('2. क्लाउड में कार्टून वीडियो बनाएं (₹0 Cost)'),
        ),
      ],
    );
  }

  Widget _buildRendersTab() {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        if (_videoCtrl != null && _videoCtrl!.value.isInitialized) ...[
          AspectRatio(
            aspectRatio: _videoCtrl!.value.aspectRatio,
            child: VideoPlayer(_videoCtrl!),
          ),
          const SizedBox(height: 8),
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              IconButton.filled(
                onPressed: () {
                  setState(() {
                    _videoCtrl!.value.isPlaying
                        ? _videoCtrl!.pause()
                        : _videoCtrl!.play();
                  });
                },
                icon: Icon(
                  _videoCtrl!.value.isPlaying ? Icons.pause : Icons.play_arrow,
                ),
              ),
              const SizedBox(width: 12),
              if (_downloadedVideo != null)
                FilledButton.icon(
                  onPressed: () =>
                      Share.shareXFiles([XFile(_downloadedVideo!.path)]),
                  icon: const Icon(Icons.share),
                  label: const Text('Share / Save'),
                ),
            ],
          ),
          const SizedBox(height: 16),
        ],
        if (_loadingRuns) const LinearProgressIndicator(),
        const Text(
          'Cloud Render History',
          style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
        ),
        const SizedBox(height: 8),
        if (_runs.isEmpty)
          const Text('अभी कोई रेंडर नहीं मिला। ऊपर Refresh दबाएं या नया वीडियो बनाएं।'),
        ..._runs.map((run) {
          final status = run['status'] ?? '';
          final conclusion = run['conclusion'] ?? '';
          final id = run['id'] as int;
          final isSuccess = status == 'completed' && conclusion == 'success';
          return Card(
            child: ListTile(
              leading: Icon(
                isSuccess
                    ? Icons.check_circle
                    : (status == 'completed' ? Icons.error : Icons.hourglass_top),
                color: isSuccess
                    ? Colors.green
                    : (status == 'completed' ? Colors.red : Colors.amber),
              ),
              title: Text('Render #$id'),
              subtitle: Text('Status: $status ${conclusion.isNotEmpty ? "($conclusion)" : ""}'),
              trailing: isSuccess
                  ? FilledButton(
                      onPressed: () => _downloadAndPlayArtifact(id),
                      child: const Text('Download'),
                    )
                  : null,
            ),
          );
        }),
      ],
    );
  }

  Widget _buildSettingsTab() {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        TextField(
          controller: _ownerCtrl,
          decoration: const InputDecoration(
            labelText: 'GitHub Username',
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _repoCtrl,
          decoration: const InputDecoration(
            labelText: 'GitHub Repo Name',
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _ghTokenCtrl,
          obscureText: true,
          decoration: const InputDecoration(
            labelText: 'GitHub PAT Token (repo + workflow)',
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _geminiKeyCtrl,
          obscureText: true,
          decoration: const InputDecoration(
            labelText: 'Gemini API Key (gemini-3.5-flash-lite)',
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 16),
        FilledButton.icon(
          onPressed: _saveSettings,
          icon: const Icon(Icons.save),
          label: const Text('Save Settings'),
        ),
      ],
    );
  }
}
