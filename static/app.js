/* Bundled QR Code Generator by Kazuhiko Arase; upstream js/dist/qrcode.js.
MIT License

Copyright (c) 2009 Kazuhiko Arase

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

*/
const panelQr = (() => {
//---------------------------------------------------------------------
//
// QR Code Generator for JavaScript
//
// Copyright (c) 2009 Kazuhiko Arase
//
// URL: http://www.d-project.com/
//
// Licensed under the MIT license:
//  http://www.opensource.org/licenses/mit-license.php
//
// The word 'QR Code' is registered trademark of
// DENSO WAVE INCORPORATED
//  http://www.denso-wave.com/qrcode/faqpatent-e.html
//
//---------------------------------------------------------------------

var qrcode = function() {

  //---------------------------------------------------------------------
  // qrcode
  //---------------------------------------------------------------------

  /**
   * qrcode
   * @param typeNumber 1 to 40
   * @param errorCorrectionLevel 'L','M','Q','H'
   */
  var qrcode = function(typeNumber, errorCorrectionLevel) {

    var PAD0 = 0xEC;
    var PAD1 = 0x11;

    var _typeNumber = typeNumber;
    var _errorCorrectionLevel = QRErrorCorrectionLevel[errorCorrectionLevel];
    var _modules = null;
    var _moduleCount = 0;
    var _dataCache = null;
    var _dataList = [];

    var _this = {};

    var makeImpl = function(test, maskPattern) {

      _moduleCount = _typeNumber * 4 + 17;
      _modules = function(moduleCount) {
        var modules = new Array(moduleCount);
        for (var row = 0; row < moduleCount; row += 1) {
          modules[row] = new Array(moduleCount);
          for (var col = 0; col < moduleCount; col += 1) {
            modules[row][col] = null;
          }
        }
        return modules;
      }(_moduleCount);

      setupPositionProbePattern(0, 0);
      setupPositionProbePattern(_moduleCount - 7, 0);
      setupPositionProbePattern(0, _moduleCount - 7);
      setupPositionAdjustPattern();
      setupTimingPattern();
      setupTypeInfo(test, maskPattern);

      if (_typeNumber >= 7) {
        setupTypeNumber(test);
      }

      if (_dataCache == null) {
        _dataCache = createData(_typeNumber, _errorCorrectionLevel, _dataList);
      }

      mapData(_dataCache, maskPattern);
    };

    var setupPositionProbePattern = function(row, col) {

      for (var r = -1; r <= 7; r += 1) {

        if (row + r <= -1 || _moduleCount <= row + r) continue;

        for (var c = -1; c <= 7; c += 1) {

          if (col + c <= -1 || _moduleCount <= col + c) continue;

          if ( (0 <= r && r <= 6 && (c == 0 || c == 6) )
              || (0 <= c && c <= 6 && (r == 0 || r == 6) )
              || (2 <= r && r <= 4 && 2 <= c && c <= 4) ) {
            _modules[row + r][col + c] = true;
          } else {
            _modules[row + r][col + c] = false;
          }
        }
      }
    };

    var getBestMaskPattern = function() {

      var minLostPoint = 0;
      var pattern = 0;

      for (var i = 0; i < 8; i += 1) {

        makeImpl(true, i);

        var lostPoint = QRUtil.getLostPoint(_this);

        if (i == 0 || minLostPoint > lostPoint) {
          minLostPoint = lostPoint;
          pattern = i;
        }
      }

      return pattern;
    };

    var setupTimingPattern = function() {

      for (var r = 8; r < _moduleCount - 8; r += 1) {
        if (_modules[r][6] != null) {
          continue;
        }
        _modules[r][6] = (r % 2 == 0);
      }

      for (var c = 8; c < _moduleCount - 8; c += 1) {
        if (_modules[6][c] != null) {
          continue;
        }
        _modules[6][c] = (c % 2 == 0);
      }
    };

    var setupPositionAdjustPattern = function() {

      var pos = QRUtil.getPatternPosition(_typeNumber);

      for (var i = 0; i < pos.length; i += 1) {

        for (var j = 0; j < pos.length; j += 1) {

          var row = pos[i];
          var col = pos[j];

          if (_modules[row][col] != null) {
            continue;
          }

          for (var r = -2; r <= 2; r += 1) {

            for (var c = -2; c <= 2; c += 1) {

              if (r == -2 || r == 2 || c == -2 || c == 2
                  || (r == 0 && c == 0) ) {
                _modules[row + r][col + c] = true;
              } else {
                _modules[row + r][col + c] = false;
              }
            }
          }
        }
      }
    };

    var setupTypeNumber = function(test) {

      var bits = QRUtil.getBCHTypeNumber(_typeNumber);

      for (var i = 0; i < 18; i += 1) {
        var mod = (!test && ( (bits >> i) & 1) == 1);
        _modules[Math.floor(i / 3)][i % 3 + _moduleCount - 8 - 3] = mod;
      }

      for (var i = 0; i < 18; i += 1) {
        var mod = (!test && ( (bits >> i) & 1) == 1);
        _modules[i % 3 + _moduleCount - 8 - 3][Math.floor(i / 3)] = mod;
      }
    };

    var setupTypeInfo = function(test, maskPattern) {

      var data = (_errorCorrectionLevel << 3) | maskPattern;
      var bits = QRUtil.getBCHTypeInfo(data);

      // vertical
      for (var i = 0; i < 15; i += 1) {

        var mod = (!test && ( (bits >> i) & 1) == 1);

        if (i < 6) {
          _modules[i][8] = mod;
        } else if (i < 8) {
          _modules[i + 1][8] = mod;
        } else {
          _modules[_moduleCount - 15 + i][8] = mod;
        }
      }

      // horizontal
      for (var i = 0; i < 15; i += 1) {

        var mod = (!test && ( (bits >> i) & 1) == 1);

        if (i < 8) {
          _modules[8][_moduleCount - i - 1] = mod;
        } else if (i < 9) {
          _modules[8][15 - i - 1 + 1] = mod;
        } else {
          _modules[8][15 - i - 1] = mod;
        }
      }

      // fixed module
      _modules[_moduleCount - 8][8] = (!test);
    };

    var mapData = function(data, maskPattern) {

      var inc = -1;
      var row = _moduleCount - 1;
      var bitIndex = 7;
      var byteIndex = 0;
      var maskFunc = QRUtil.getMaskFunction(maskPattern);

      for (var col = _moduleCount - 1; col > 0; col -= 2) {

        if (col == 6) col -= 1;

        while (true) {

          for (var c = 0; c < 2; c += 1) {

            if (_modules[row][col - c] == null) {

              var dark = false;

              if (byteIndex < data.length) {
                dark = ( ( (data[byteIndex] >>> bitIndex) & 1) == 1);
              }

              var mask = maskFunc(row, col - c);

              if (mask) {
                dark = !dark;
              }

              _modules[row][col - c] = dark;
              bitIndex -= 1;

              if (bitIndex == -1) {
                byteIndex += 1;
                bitIndex = 7;
              }
            }
          }

          row += inc;

          if (row < 0 || _moduleCount <= row) {
            row -= inc;
            inc = -inc;
            break;
          }
        }
      }
    };

    var createBytes = function(buffer, rsBlocks) {

      var offset = 0;

      var maxDcCount = 0;
      var maxEcCount = 0;

      var dcdata = new Array(rsBlocks.length);
      var ecdata = new Array(rsBlocks.length);

      for (var r = 0; r < rsBlocks.length; r += 1) {

        var dcCount = rsBlocks[r].dataCount;
        var ecCount = rsBlocks[r].totalCount - dcCount;

        maxDcCount = Math.max(maxDcCount, dcCount);
        maxEcCount = Math.max(maxEcCount, ecCount);

        dcdata[r] = new Array(dcCount);

        for (var i = 0; i < dcdata[r].length; i += 1) {
          dcdata[r][i] = 0xff & buffer.getBuffer()[i + offset];
        }
        offset += dcCount;

        var rsPoly = QRUtil.getErrorCorrectPolynomial(ecCount);
        var rawPoly = qrPolynomial(dcdata[r], rsPoly.getLength() - 1);

        var modPoly = rawPoly.mod(rsPoly);
        ecdata[r] = new Array(rsPoly.getLength() - 1);
        for (var i = 0; i < ecdata[r].length; i += 1) {
          var modIndex = i + modPoly.getLength() - ecdata[r].length;
          ecdata[r][i] = (modIndex >= 0)? modPoly.getAt(modIndex) : 0;
        }
      }

      var totalCodeCount = 0;
      for (var i = 0; i < rsBlocks.length; i += 1) {
        totalCodeCount += rsBlocks[i].totalCount;
      }

      var data = new Array(totalCodeCount);
      var index = 0;

      for (var i = 0; i < maxDcCount; i += 1) {
        for (var r = 0; r < rsBlocks.length; r += 1) {
          if (i < dcdata[r].length) {
            data[index] = dcdata[r][i];
            index += 1;
          }
        }
      }

      for (var i = 0; i < maxEcCount; i += 1) {
        for (var r = 0; r < rsBlocks.length; r += 1) {
          if (i < ecdata[r].length) {
            data[index] = ecdata[r][i];
            index += 1;
          }
        }
      }

      return data;
    };

    var createData = function(typeNumber, errorCorrectionLevel, dataList) {

      var rsBlocks = QRRSBlock.getRSBlocks(typeNumber, errorCorrectionLevel);

      var buffer = qrBitBuffer();

      for (var i = 0; i < dataList.length; i += 1) {
        var data = dataList[i];
        buffer.put(data.getMode(), 4);
        buffer.put(data.getLength(), QRUtil.getLengthInBits(data.getMode(), typeNumber) );
        data.write(buffer);
      }

      // calc num max data.
      var totalDataCount = 0;
      for (var i = 0; i < rsBlocks.length; i += 1) {
        totalDataCount += rsBlocks[i].dataCount;
      }

      if (buffer.getLengthInBits() > totalDataCount * 8) {
        throw 'code length overflow. ('
          + buffer.getLengthInBits()
          + '>'
          + totalDataCount * 8
          + ')';
      }

      // end code
      if (buffer.getLengthInBits() + 4 <= totalDataCount * 8) {
        buffer.put(0, 4);
      }

      // padding
      while (buffer.getLengthInBits() % 8 != 0) {
        buffer.putBit(false);
      }

      // padding
      while (true) {

        if (buffer.getLengthInBits() >= totalDataCount * 8) {
          break;
        }
        buffer.put(PAD0, 8);

        if (buffer.getLengthInBits() >= totalDataCount * 8) {
          break;
        }
        buffer.put(PAD1, 8);
      }

      return createBytes(buffer, rsBlocks);
    };

    _this.addData = function(data, mode) {

      mode = mode || 'Byte';

      var newData = null;

      switch(mode) {
      case 'Numeric' :
        newData = qrNumber(data);
        break;
      case 'Alphanumeric' :
        newData = qrAlphaNum(data);
        break;
      case 'Byte' :
        newData = qr8BitByte(data);
        break;
      case 'Kanji' :
        newData = qrKanji(data);
        break;
      default :
        throw 'mode:' + mode;
      }

      _dataList.push(newData);
      _dataCache = null;
    };

    _this.isDark = function(row, col) {
      if (row < 0 || _moduleCount <= row || col < 0 || _moduleCount <= col) {
        throw row + ',' + col;
      }
      return _modules[row][col];
    };

    _this.getModuleCount = function() {
      return _moduleCount;
    };

    _this.make = function() {
      if (_typeNumber < 1) {
        var typeNumber = 1;

        for (; typeNumber < 40; typeNumber++) {
          var rsBlocks = QRRSBlock.getRSBlocks(typeNumber, _errorCorrectionLevel);
          var buffer = qrBitBuffer();

          for (var i = 0; i < _dataList.length; i++) {
            var data = _dataList[i];
            buffer.put(data.getMode(), 4);
            buffer.put(data.getLength(), QRUtil.getLengthInBits(data.getMode(), typeNumber) );
            data.write(buffer);
          }

          var totalDataCount = 0;
          for (var i = 0; i < rsBlocks.length; i++) {
            totalDataCount += rsBlocks[i].dataCount;
          }

          if (buffer.getLengthInBits() <= totalDataCount * 8) {
            break;
          }
        }

        _typeNumber = typeNumber;
      }

      makeImpl(false, getBestMaskPattern() );
    };

    _this.createTableTag = function(cellSize, margin) {

      cellSize = cellSize || 2;
      margin = (typeof margin == 'undefined')? cellSize * 4 : margin;

      var qrHtml = '';

      qrHtml += '<table style="';
      qrHtml += ' border-width: 0px; border-style: none;';
      qrHtml += ' border-collapse: collapse;';
      qrHtml += ' padding: 0px; margin: ' + margin + 'px;';
      qrHtml += '">';
      qrHtml += '<tbody>';

      for (var r = 0; r < _this.getModuleCount(); r += 1) {

        qrHtml += '<tr>';

        for (var c = 0; c < _this.getModuleCount(); c += 1) {
          qrHtml += '<td style="';
          qrHtml += ' border-width: 0px; border-style: none;';
          qrHtml += ' border-collapse: collapse;';
          qrHtml += ' padding: 0px; margin: 0px;';
          qrHtml += ' width: ' + cellSize + 'px;';
          qrHtml += ' height: ' + cellSize + 'px;';
          qrHtml += ' background-color: ';
          qrHtml += _this.isDark(r, c)? '#000000' : '#ffffff';
          qrHtml += ';';
          qrHtml += '"/>';
        }

        qrHtml += '</tr>';
      }

      qrHtml += '</tbody>';
      qrHtml += '</table>';

      return qrHtml;
    };

    _this.createSvgTag = function(cellSize, margin, alt, title) {

      var opts = {};
      if (typeof arguments[0] == 'object') {
        // Called by options.
        opts = arguments[0];
        // overwrite cellSize and margin.
        cellSize = opts.cellSize;
        margin = opts.margin;
        alt = opts.alt;
        title = opts.title;
      }

      cellSize = cellSize || 2;
      margin = (typeof margin == 'undefined')? cellSize * 4 : margin;

      // Compose alt property surrogate
      alt = (typeof alt === 'string') ? {text: alt} : alt || {};
      alt.text = alt.text || null;
      alt.id = (alt.text) ? alt.id || 'qrcode-description' : null;

      // Compose title property surrogate
      title = (typeof title === 'string') ? {text: title} : title || {};
      title.text = title.text || null;
      title.id = (title.text) ? title.id || 'qrcode-title' : null;

      var size = _this.getModuleCount() * cellSize + margin * 2;
      var c, mc, r, mr, qrSvg='', rect;

      rect = 'l' + cellSize + ',0 0,' + cellSize +
        ' -' + cellSize + ',0 0,-' + cellSize + 'z ';

      qrSvg += '<svg version="1.1" xmlns="http://www.w3.org/2000/svg"';
      qrSvg += !opts.scalable ? ' width="' + size + 'px" height="' + size + 'px"' : '';
      qrSvg += ' viewBox="0 0 ' + size + ' ' + size + '" ';
      qrSvg += ' preserveAspectRatio="xMinYMin meet"';
      qrSvg += (title.text || alt.text) ? ' role="img" aria-labelledby="' +
          escapeXml([title.id, alt.id].join(' ').trim() ) + '"' : '';
      qrSvg += '>';
      qrSvg += (title.text) ? '<title id="' + escapeXml(title.id) + '">' +
          escapeXml(title.text) + '</title>' : '';
      qrSvg += (alt.text) ? '<description id="' + escapeXml(alt.id) + '">' +
          escapeXml(alt.text) + '</description>' : '';
      qrSvg += '<rect width="100%" height="100%" fill="white" cx="0" cy="0"/>';
      qrSvg += '<path d="';

      for (r = 0; r < _this.getModuleCount(); r += 1) {
        mr = r * cellSize + margin;
        for (c = 0; c < _this.getModuleCount(); c += 1) {
          if (_this.isDark(r, c) ) {
            mc = c*cellSize+margin;
            qrSvg += 'M' + mc + ',' + mr + rect;
          }
        }
      }

      qrSvg += '" stroke="transparent" fill="black"/>';
      qrSvg += '</svg>';

      return qrSvg;
    };

    _this.createDataURL = function(cellSize, margin) {

      cellSize = cellSize || 2;
      margin = (typeof margin == 'undefined')? cellSize * 4 : margin;

      var size = _this.getModuleCount() * cellSize + margin * 2;
      var min = margin;
      var max = size - margin;

      return createDataURL(size, size, function(x, y) {
        if (min <= x && x < max && min <= y && y < max) {
          var c = Math.floor( (x - min) / cellSize);
          var r = Math.floor( (y - min) / cellSize);
          return _this.isDark(r, c)? 0 : 1;
        } else {
          return 1;
        }
      } );
    };

    _this.createImgTag = function(cellSize, margin, alt) {

      cellSize = cellSize || 2;
      margin = (typeof margin == 'undefined')? cellSize * 4 : margin;

      var size = _this.getModuleCount() * cellSize + margin * 2;

      var img = '';
      img += '<img';
      img += '\u0020src="';
      img += _this.createDataURL(cellSize, margin);
      img += '"';
      img += '\u0020width="';
      img += size;
      img += '"';
      img += '\u0020height="';
      img += size;
      img += '"';
      if (alt) {
        img += '\u0020alt="';
        img += escapeXml(alt);
        img += '"';
      }
      img += '/>';

      return img;
    };

    var escapeXml = function(s) {
      var escaped = '';
      for (var i = 0; i < s.length; i += 1) {
        var c = s.charAt(i);
        switch(c) {
        case '<': escaped += '&lt;'; break;
        case '>': escaped += '&gt;'; break;
        case '&': escaped += '&amp;'; break;
        case '"': escaped += '&quot;'; break;
        default : escaped += c; break;
        }
      }
      return escaped;
    };

    var _createHalfASCII = function(margin) {
      var cellSize = 1;
      margin = (typeof margin == 'undefined')? cellSize * 2 : margin;

      var size = _this.getModuleCount() * cellSize + margin * 2;
      var min = margin;
      var max = size - margin;

      var y, x, r1, r2, p;

      var blocks = {
        '██': '█',
        '█ ': '▀',
        ' █': '▄',
        '  ': ' '
      };

      var blocksLastLineNoMargin = {
        '██': '▀',
        '█ ': '▀',
        ' █': ' ',
        '  ': ' '
      };

      var ascii = '';
      for (y = 0; y < size; y += 2) {
        r1 = Math.floor((y - min) / cellSize);
        r2 = Math.floor((y + 1 - min) / cellSize);
        for (x = 0; x < size; x += 1) {
          p = '█';

          if (min <= x && x < max && min <= y && y < max && _this.isDark(r1, Math.floor((x - min) / cellSize))) {
            p = ' ';
          }

          if (min <= x && x < max && min <= y+1 && y+1 < max && _this.isDark(r2, Math.floor((x - min) / cellSize))) {
            p += ' ';
          }
          else {
            p += '█';
          }

          // Output 2 characters per pixel, to create full square. 1 character per pixels gives only half width of square.
          ascii += (margin < 1 && y+1 >= max) ? blocksLastLineNoMargin[p] : blocks[p];
        }

        ascii += '\n';
      }

      if (size % 2 && margin > 0) {
        return ascii.substring(0, ascii.length - size - 1) + Array(size+1).join('▀');
      }

      return ascii.substring(0, ascii.length-1);
    };

    _this.createASCII = function(cellSize, margin) {
      cellSize = cellSize || 1;

      if (cellSize < 2) {
        return _createHalfASCII(margin);
      }

      cellSize -= 1;
      margin = (typeof margin == 'undefined')? cellSize * 2 : margin;

      var size = _this.getModuleCount() * cellSize + margin * 2;
      var min = margin;
      var max = size - margin;

      var y, x, r, p;

      var white = Array(cellSize+1).join('██');
      var black = Array(cellSize+1).join('  ');

      var ascii = '';
      var line = '';
      for (y = 0; y < size; y += 1) {
        r = Math.floor( (y - min) / cellSize);
        line = '';
        for (x = 0; x < size; x += 1) {
          p = 1;

          if (min <= x && x < max && min <= y && y < max && _this.isDark(r, Math.floor((x - min) / cellSize))) {
            p = 0;
          }

          // Output 2 characters per pixel, to create full square. 1 character per pixels gives only half width of square.
          line += p ? white : black;
        }

        for (r = 0; r < cellSize; r += 1) {
          ascii += line + '\n';
        }
      }

      return ascii.substring(0, ascii.length-1);
    };

    _this.renderTo2dContext = function(context, cellSize) {
      cellSize = cellSize || 2;
      var length = _this.getModuleCount();
      for (var row = 0; row < length; row++) {
        for (var col = 0; col < length; col++) {
          context.fillStyle = _this.isDark(row, col) ? 'black' : 'white';
          context.fillRect(col * cellSize, row * cellSize, cellSize, cellSize);
        }
      }
    }

    return _this;
  };

  //---------------------------------------------------------------------
  // qrcode.stringToBytes
  //---------------------------------------------------------------------

  qrcode.stringToBytesFuncs = {
    'default' : function(s) {
      var bytes = [];
      for (var i = 0; i < s.length; i += 1) {
        var c = s.charCodeAt(i);
        bytes.push(c & 0xff);
      }
      return bytes;
    }
  };

  qrcode.stringToBytes = qrcode.stringToBytesFuncs['default'];

  //---------------------------------------------------------------------
  // qrcode.createStringToBytes
  //---------------------------------------------------------------------

  /**
   * @param unicodeData base64 string of byte array.
   * [16bit Unicode],[16bit Bytes], ...
   * @param numChars
   */
  qrcode.createStringToBytes = function(unicodeData, numChars) {

    // create conversion map.

    var unicodeMap = function() {

      var bin = base64DecodeInputStream(unicodeData);
      var read = function() {
        var b = bin.read();
        if (b == -1) throw 'eof';
        return b;
      };

      var count = 0;
      var unicodeMap = {};
      while (true) {
        var b0 = bin.read();
        if (b0 == -1) break;
        var b1 = read();
        var b2 = read();
        var b3 = read();
        var k = String.fromCharCode( (b0 << 8) | b1);
        var v = (b2 << 8) | b3;
        unicodeMap[k] = v;
        count += 1;
      }
      if (count != numChars) {
        throw count + ' != ' + numChars;
      }

      return unicodeMap;
    }();

    var unknownChar = '?'.charCodeAt(0);

    return function(s) {
      var bytes = [];
      for (var i = 0; i < s.length; i += 1) {
        var c = s.charCodeAt(i);
        if (c < 128) {
          bytes.push(c);
        } else {
          var b = unicodeMap[s.charAt(i)];
          if (typeof b == 'number') {
            if ( (b & 0xff) == b) {
              // 1byte
              bytes.push(b);
            } else {
              // 2bytes
              bytes.push(b >>> 8);
              bytes.push(b & 0xff);
            }
          } else {
            bytes.push(unknownChar);
          }
        }
      }
      return bytes;
    };
  };

  //---------------------------------------------------------------------
  // QRMode
  //---------------------------------------------------------------------

  var QRMode = {
    MODE_NUMBER :    1 << 0,
    MODE_ALPHA_NUM : 1 << 1,
    MODE_8BIT_BYTE : 1 << 2,
    MODE_KANJI :     1 << 3
  };

  //---------------------------------------------------------------------
  // QRErrorCorrectionLevel
  //---------------------------------------------------------------------

  var QRErrorCorrectionLevel = {
    L : 1,
    M : 0,
    Q : 3,
    H : 2
  };

  //---------------------------------------------------------------------
  // QRMaskPattern
  //---------------------------------------------------------------------

  var QRMaskPattern = {
    PATTERN000 : 0,
    PATTERN001 : 1,
    PATTERN010 : 2,
    PATTERN011 : 3,
    PATTERN100 : 4,
    PATTERN101 : 5,
    PATTERN110 : 6,
    PATTERN111 : 7
  };

  //---------------------------------------------------------------------
  // QRUtil
  //---------------------------------------------------------------------

  var QRUtil = function() {

    var PATTERN_POSITION_TABLE = [
      [],
      [6, 18],
      [6, 22],
      [6, 26],
      [6, 30],
      [6, 34],
      [6, 22, 38],
      [6, 24, 42],
      [6, 26, 46],
      [6, 28, 50],
      [6, 30, 54],
      [6, 32, 58],
      [6, 34, 62],
      [6, 26, 46, 66],
      [6, 26, 48, 70],
      [6, 26, 50, 74],
      [6, 30, 54, 78],
      [6, 30, 56, 82],
      [6, 30, 58, 86],
      [6, 34, 62, 90],
      [6, 28, 50, 72, 94],
      [6, 26, 50, 74, 98],
      [6, 30, 54, 78, 102],
      [6, 28, 54, 80, 106],
      [6, 32, 58, 84, 110],
      [6, 30, 58, 86, 114],
      [6, 34, 62, 90, 118],
      [6, 26, 50, 74, 98, 122],
      [6, 30, 54, 78, 102, 126],
      [6, 26, 52, 78, 104, 130],
      [6, 30, 56, 82, 108, 134],
      [6, 34, 60, 86, 112, 138],
      [6, 30, 58, 86, 114, 142],
      [6, 34, 62, 90, 118, 146],
      [6, 30, 54, 78, 102, 126, 150],
      [6, 24, 50, 76, 102, 128, 154],
      [6, 28, 54, 80, 106, 132, 158],
      [6, 32, 58, 84, 110, 136, 162],
      [6, 26, 54, 82, 110, 138, 166],
      [6, 30, 58, 86, 114, 142, 170]
    ];
    var G15 = (1 << 10) | (1 << 8) | (1 << 5) | (1 << 4) | (1 << 2) | (1 << 1) | (1 << 0);
    var G18 = (1 << 12) | (1 << 11) | (1 << 10) | (1 << 9) | (1 << 8) | (1 << 5) | (1 << 2) | (1 << 0);
    var G15_MASK = (1 << 14) | (1 << 12) | (1 << 10) | (1 << 4) | (1 << 1);

    var _this = {};

    var getBCHDigit = function(data) {
      var digit = 0;
      while (data != 0) {
        digit += 1;
        data >>>= 1;
      }
      return digit;
    };

    _this.getBCHTypeInfo = function(data) {
      var d = data << 10;
      while (getBCHDigit(d) - getBCHDigit(G15) >= 0) {
        d ^= (G15 << (getBCHDigit(d) - getBCHDigit(G15) ) );
      }
      return ( (data << 10) | d) ^ G15_MASK;
    };

    _this.getBCHTypeNumber = function(data) {
      var d = data << 12;
      while (getBCHDigit(d) - getBCHDigit(G18) >= 0) {
        d ^= (G18 << (getBCHDigit(d) - getBCHDigit(G18) ) );
      }
      return (data << 12) | d;
    };

    _this.getPatternPosition = function(typeNumber) {
      return PATTERN_POSITION_TABLE[typeNumber - 1];
    };

    _this.getMaskFunction = function(maskPattern) {

      switch (maskPattern) {

      case QRMaskPattern.PATTERN000 :
        return function(i, j) { return (i + j) % 2 == 0; };
      case QRMaskPattern.PATTERN001 :
        return function(i, j) { return i % 2 == 0; };
      case QRMaskPattern.PATTERN010 :
        return function(i, j) { return j % 3 == 0; };
      case QRMaskPattern.PATTERN011 :
        return function(i, j) { return (i + j) % 3 == 0; };
      case QRMaskPattern.PATTERN100 :
        return function(i, j) { return (Math.floor(i / 2) + Math.floor(j / 3) ) % 2 == 0; };
      case QRMaskPattern.PATTERN101 :
        return function(i, j) { return (i * j) % 2 + (i * j) % 3 == 0; };
      case QRMaskPattern.PATTERN110 :
        return function(i, j) { return ( (i * j) % 2 + (i * j) % 3) % 2 == 0; };
      case QRMaskPattern.PATTERN111 :
        return function(i, j) { return ( (i * j) % 3 + (i + j) % 2) % 2 == 0; };

      default :
        throw 'bad maskPattern:' + maskPattern;
      }
    };

    _this.getErrorCorrectPolynomial = function(errorCorrectLength) {
      var a = qrPolynomial([1], 0);
      for (var i = 0; i < errorCorrectLength; i += 1) {
        a = a.multiply(qrPolynomial([1, QRMath.gexp(i)], 0) );
      }
      return a;
    };

    _this.getLengthInBits = function(mode, type) {

      if (1 <= type && type < 10) {

        // 1 - 9

        switch(mode) {
        case QRMode.MODE_NUMBER    : return 10;
        case QRMode.MODE_ALPHA_NUM : return 9;
        case QRMode.MODE_8BIT_BYTE : return 8;
        case QRMode.MODE_KANJI     : return 8;
        default :
          throw 'mode:' + mode;
        }

      } else if (type < 27) {

        // 10 - 26

        switch(mode) {
        case QRMode.MODE_NUMBER    : return 12;
        case QRMode.MODE_ALPHA_NUM : return 11;
        case QRMode.MODE_8BIT_BYTE : return 16;
        case QRMode.MODE_KANJI     : return 10;
        default :
          throw 'mode:' + mode;
        }

      } else if (type < 41) {

        // 27 - 40

        switch(mode) {
        case QRMode.MODE_NUMBER    : return 14;
        case QRMode.MODE_ALPHA_NUM : return 13;
        case QRMode.MODE_8BIT_BYTE : return 16;
        case QRMode.MODE_KANJI     : return 12;
        default :
          throw 'mode:' + mode;
        }

      } else {
        throw 'type:' + type;
      }
    };

    _this.getLostPoint = function(qrcode) {

      var moduleCount = qrcode.getModuleCount();

      var lostPoint = 0;

      // LEVEL1

      for (var row = 0; row < moduleCount; row += 1) {
        for (var col = 0; col < moduleCount; col += 1) {

          var sameCount = 0;
          var dark = qrcode.isDark(row, col);

          for (var r = -1; r <= 1; r += 1) {

            if (row + r < 0 || moduleCount <= row + r) {
              continue;
            }

            for (var c = -1; c <= 1; c += 1) {

              if (col + c < 0 || moduleCount <= col + c) {
                continue;
              }

              if (r == 0 && c == 0) {
                continue;
              }

              if (dark == qrcode.isDark(row + r, col + c) ) {
                sameCount += 1;
              }
            }
          }

          if (sameCount > 5) {
            lostPoint += (3 + sameCount - 5);
          }
        }
      };

      // LEVEL2

      for (var row = 0; row < moduleCount - 1; row += 1) {
        for (var col = 0; col < moduleCount - 1; col += 1) {
          var count = 0;
          if (qrcode.isDark(row, col) ) count += 1;
          if (qrcode.isDark(row + 1, col) ) count += 1;
          if (qrcode.isDark(row, col + 1) ) count += 1;
          if (qrcode.isDark(row + 1, col + 1) ) count += 1;
          if (count == 0 || count == 4) {
            lostPoint += 3;
          }
        }
      }

      // LEVEL3

      for (var row = 0; row < moduleCount; row += 1) {
        for (var col = 0; col < moduleCount - 6; col += 1) {
          if (qrcode.isDark(row, col)
              && !qrcode.isDark(row, col + 1)
              &&  qrcode.isDark(row, col + 2)
              &&  qrcode.isDark(row, col + 3)
              &&  qrcode.isDark(row, col + 4)
              && !qrcode.isDark(row, col + 5)
              &&  qrcode.isDark(row, col + 6) ) {
            lostPoint += 40;
          }
        }
      }

      for (var col = 0; col < moduleCount; col += 1) {
        for (var row = 0; row < moduleCount - 6; row += 1) {
          if (qrcode.isDark(row, col)
              && !qrcode.isDark(row + 1, col)
              &&  qrcode.isDark(row + 2, col)
              &&  qrcode.isDark(row + 3, col)
              &&  qrcode.isDark(row + 4, col)
              && !qrcode.isDark(row + 5, col)
              &&  qrcode.isDark(row + 6, col) ) {
            lostPoint += 40;
          }
        }
      }

      // LEVEL4

      var darkCount = 0;

      for (var col = 0; col < moduleCount; col += 1) {
        for (var row = 0; row < moduleCount; row += 1) {
          if (qrcode.isDark(row, col) ) {
            darkCount += 1;
          }
        }
      }

      var ratio = Math.abs(100 * darkCount / moduleCount / moduleCount - 50) / 5;
      lostPoint += ratio * 10;

      return lostPoint;
    };

    return _this;
  }();

  //---------------------------------------------------------------------
  // QRMath
  //---------------------------------------------------------------------

  var QRMath = function() {

    var EXP_TABLE = new Array(256);
    var LOG_TABLE = new Array(256);

    // initialize tables
    for (var i = 0; i < 8; i += 1) {
      EXP_TABLE[i] = 1 << i;
    }
    for (var i = 8; i < 256; i += 1) {
      EXP_TABLE[i] = EXP_TABLE[i - 4]
        ^ EXP_TABLE[i - 5]
        ^ EXP_TABLE[i - 6]
        ^ EXP_TABLE[i - 8];
    }
    for (var i = 0; i < 255; i += 1) {
      LOG_TABLE[EXP_TABLE[i] ] = i;
    }

    var _this = {};

    _this.glog = function(n) {

      if (n < 1) {
        throw 'glog(' + n + ')';
      }

      return LOG_TABLE[n];
    };

    _this.gexp = function(n) {

      while (n < 0) {
        n += 255;
      }

      while (n >= 256) {
        n -= 255;
      }

      return EXP_TABLE[n];
    };

    return _this;
  }();

  //---------------------------------------------------------------------
  // qrPolynomial
  //---------------------------------------------------------------------

  function qrPolynomial(num, shift) {

    if (typeof num.length == 'undefined') {
      throw num.length + '/' + shift;
    }

    var _num = function() {
      var offset = 0;
      while (offset < num.length && num[offset] == 0) {
        offset += 1;
      }
      var _num = new Array(num.length - offset + shift);
      for (var i = 0; i < num.length - offset; i += 1) {
        _num[i] = num[i + offset];
      }
      return _num;
    }();

    var _this = {};

    _this.getAt = function(index) {
      return _num[index];
    };

    _this.getLength = function() {
      return _num.length;
    };

    _this.multiply = function(e) {

      var num = new Array(_this.getLength() + e.getLength() - 1);

      for (var i = 0; i < _this.getLength(); i += 1) {
        for (var j = 0; j < e.getLength(); j += 1) {
          num[i + j] ^= QRMath.gexp(QRMath.glog(_this.getAt(i) ) + QRMath.glog(e.getAt(j) ) );
        }
      }

      return qrPolynomial(num, 0);
    };

    _this.mod = function(e) {

      if (_this.getLength() - e.getLength() < 0) {
        return _this;
      }

      var ratio = QRMath.glog(_this.getAt(0) ) - QRMath.glog(e.getAt(0) );

      var num = new Array(_this.getLength() );
      for (var i = 0; i < _this.getLength(); i += 1) {
        num[i] = _this.getAt(i);
      }

      for (var i = 0; i < e.getLength(); i += 1) {
        num[i] ^= QRMath.gexp(QRMath.glog(e.getAt(i) ) + ratio);
      }

      // recursive call
      return qrPolynomial(num, 0).mod(e);
    };

    return _this;
  };

  //---------------------------------------------------------------------
  // QRRSBlock
  //---------------------------------------------------------------------

  var QRRSBlock = function() {

    var RS_BLOCK_TABLE = [

      // L
      // M
      // Q
      // H

      // 1
      [1, 26, 19],
      [1, 26, 16],
      [1, 26, 13],
      [1, 26, 9],

      // 2
      [1, 44, 34],
      [1, 44, 28],
      [1, 44, 22],
      [1, 44, 16],

      // 3
      [1, 70, 55],
      [1, 70, 44],
      [2, 35, 17],
      [2, 35, 13],

      // 4
      [1, 100, 80],
      [2, 50, 32],
      [2, 50, 24],
      [4, 25, 9],

      // 5
      [1, 134, 108],
      [2, 67, 43],
      [2, 33, 15, 2, 34, 16],
      [2, 33, 11, 2, 34, 12],

      // 6
      [2, 86, 68],
      [4, 43, 27],
      [4, 43, 19],
      [4, 43, 15],

      // 7
      [2, 98, 78],
      [4, 49, 31],
      [2, 32, 14, 4, 33, 15],
      [4, 39, 13, 1, 40, 14],

      // 8
      [2, 121, 97],
      [2, 60, 38, 2, 61, 39],
      [4, 40, 18, 2, 41, 19],
      [4, 40, 14, 2, 41, 15],

      // 9
      [2, 146, 116],
      [3, 58, 36, 2, 59, 37],
      [4, 36, 16, 4, 37, 17],
      [4, 36, 12, 4, 37, 13],

      // 10
      [2, 86, 68, 2, 87, 69],
      [4, 69, 43, 1, 70, 44],
      [6, 43, 19, 2, 44, 20],
      [6, 43, 15, 2, 44, 16],

      // 11
      [4, 101, 81],
      [1, 80, 50, 4, 81, 51],
      [4, 50, 22, 4, 51, 23],
      [3, 36, 12, 8, 37, 13],

      // 12
      [2, 116, 92, 2, 117, 93],
      [6, 58, 36, 2, 59, 37],
      [4, 46, 20, 6, 47, 21],
      [7, 42, 14, 4, 43, 15],

      // 13
      [4, 133, 107],
      [8, 59, 37, 1, 60, 38],
      [8, 44, 20, 4, 45, 21],
      [12, 33, 11, 4, 34, 12],

      // 14
      [3, 145, 115, 1, 146, 116],
      [4, 64, 40, 5, 65, 41],
      [11, 36, 16, 5, 37, 17],
      [11, 36, 12, 5, 37, 13],

      // 15
      [5, 109, 87, 1, 110, 88],
      [5, 65, 41, 5, 66, 42],
      [5, 54, 24, 7, 55, 25],
      [11, 36, 12, 7, 37, 13],

      // 16
      [5, 122, 98, 1, 123, 99],
      [7, 73, 45, 3, 74, 46],
      [15, 43, 19, 2, 44, 20],
      [3, 45, 15, 13, 46, 16],

      // 17
      [1, 135, 107, 5, 136, 108],
      [10, 74, 46, 1, 75, 47],
      [1, 50, 22, 15, 51, 23],
      [2, 42, 14, 17, 43, 15],

      // 18
      [5, 150, 120, 1, 151, 121],
      [9, 69, 43, 4, 70, 44],
      [17, 50, 22, 1, 51, 23],
      [2, 42, 14, 19, 43, 15],

      // 19
      [3, 141, 113, 4, 142, 114],
      [3, 70, 44, 11, 71, 45],
      [17, 47, 21, 4, 48, 22],
      [9, 39, 13, 16, 40, 14],

      // 20
      [3, 135, 107, 5, 136, 108],
      [3, 67, 41, 13, 68, 42],
      [15, 54, 24, 5, 55, 25],
      [15, 43, 15, 10, 44, 16],

      // 21
      [4, 144, 116, 4, 145, 117],
      [17, 68, 42],
      [17, 50, 22, 6, 51, 23],
      [19, 46, 16, 6, 47, 17],

      // 22
      [2, 139, 111, 7, 140, 112],
      [17, 74, 46],
      [7, 54, 24, 16, 55, 25],
      [34, 37, 13],

      // 23
      [4, 151, 121, 5, 152, 122],
      [4, 75, 47, 14, 76, 48],
      [11, 54, 24, 14, 55, 25],
      [16, 45, 15, 14, 46, 16],

      // 24
      [6, 147, 117, 4, 148, 118],
      [6, 73, 45, 14, 74, 46],
      [11, 54, 24, 16, 55, 25],
      [30, 46, 16, 2, 47, 17],

      // 25
      [8, 132, 106, 4, 133, 107],
      [8, 75, 47, 13, 76, 48],
      [7, 54, 24, 22, 55, 25],
      [22, 45, 15, 13, 46, 16],

      // 26
      [10, 142, 114, 2, 143, 115],
      [19, 74, 46, 4, 75, 47],
      [28, 50, 22, 6, 51, 23],
      [33, 46, 16, 4, 47, 17],

      // 27
      [8, 152, 122, 4, 153, 123],
      [22, 73, 45, 3, 74, 46],
      [8, 53, 23, 26, 54, 24],
      [12, 45, 15, 28, 46, 16],

      // 28
      [3, 147, 117, 10, 148, 118],
      [3, 73, 45, 23, 74, 46],
      [4, 54, 24, 31, 55, 25],
      [11, 45, 15, 31, 46, 16],

      // 29
      [7, 146, 116, 7, 147, 117],
      [21, 73, 45, 7, 74, 46],
      [1, 53, 23, 37, 54, 24],
      [19, 45, 15, 26, 46, 16],

      // 30
      [5, 145, 115, 10, 146, 116],
      [19, 75, 47, 10, 76, 48],
      [15, 54, 24, 25, 55, 25],
      [23, 45, 15, 25, 46, 16],

      // 31
      [13, 145, 115, 3, 146, 116],
      [2, 74, 46, 29, 75, 47],
      [42, 54, 24, 1, 55, 25],
      [23, 45, 15, 28, 46, 16],

      // 32
      [17, 145, 115],
      [10, 74, 46, 23, 75, 47],
      [10, 54, 24, 35, 55, 25],
      [19, 45, 15, 35, 46, 16],

      // 33
      [17, 145, 115, 1, 146, 116],
      [14, 74, 46, 21, 75, 47],
      [29, 54, 24, 19, 55, 25],
      [11, 45, 15, 46, 46, 16],

      // 34
      [13, 145, 115, 6, 146, 116],
      [14, 74, 46, 23, 75, 47],
      [44, 54, 24, 7, 55, 25],
      [59, 46, 16, 1, 47, 17],

      // 35
      [12, 151, 121, 7, 152, 122],
      [12, 75, 47, 26, 76, 48],
      [39, 54, 24, 14, 55, 25],
      [22, 45, 15, 41, 46, 16],

      // 36
      [6, 151, 121, 14, 152, 122],
      [6, 75, 47, 34, 76, 48],
      [46, 54, 24, 10, 55, 25],
      [2, 45, 15, 64, 46, 16],

      // 37
      [17, 152, 122, 4, 153, 123],
      [29, 74, 46, 14, 75, 47],
      [49, 54, 24, 10, 55, 25],
      [24, 45, 15, 46, 46, 16],

      // 38
      [4, 152, 122, 18, 153, 123],
      [13, 74, 46, 32, 75, 47],
      [48, 54, 24, 14, 55, 25],
      [42, 45, 15, 32, 46, 16],

      // 39
      [20, 147, 117, 4, 148, 118],
      [40, 75, 47, 7, 76, 48],
      [43, 54, 24, 22, 55, 25],
      [10, 45, 15, 67, 46, 16],

      // 40
      [19, 148, 118, 6, 149, 119],
      [18, 75, 47, 31, 76, 48],
      [34, 54, 24, 34, 55, 25],
      [20, 45, 15, 61, 46, 16]
    ];

    var qrRSBlock = function(totalCount, dataCount) {
      var _this = {};
      _this.totalCount = totalCount;
      _this.dataCount = dataCount;
      return _this;
    };

    var _this = {};

    var getRsBlockTable = function(typeNumber, errorCorrectionLevel) {

      switch(errorCorrectionLevel) {
      case QRErrorCorrectionLevel.L :
        return RS_BLOCK_TABLE[(typeNumber - 1) * 4 + 0];
      case QRErrorCorrectionLevel.M :
        return RS_BLOCK_TABLE[(typeNumber - 1) * 4 + 1];
      case QRErrorCorrectionLevel.Q :
        return RS_BLOCK_TABLE[(typeNumber - 1) * 4 + 2];
      case QRErrorCorrectionLevel.H :
        return RS_BLOCK_TABLE[(typeNumber - 1) * 4 + 3];
      default :
        return undefined;
      }
    };

    _this.getRSBlocks = function(typeNumber, errorCorrectionLevel) {

      var rsBlock = getRsBlockTable(typeNumber, errorCorrectionLevel);

      if (typeof rsBlock == 'undefined') {
        throw 'bad rs block @ typeNumber:' + typeNumber +
            '/errorCorrectionLevel:' + errorCorrectionLevel;
      }

      var length = rsBlock.length / 3;

      var list = [];

      for (var i = 0; i < length; i += 1) {

        var count = rsBlock[i * 3 + 0];
        var totalCount = rsBlock[i * 3 + 1];
        var dataCount = rsBlock[i * 3 + 2];

        for (var j = 0; j < count; j += 1) {
          list.push(qrRSBlock(totalCount, dataCount) );
        }
      }

      return list;
    };

    return _this;
  }();

  //---------------------------------------------------------------------
  // qrBitBuffer
  //---------------------------------------------------------------------

  var qrBitBuffer = function() {

    var _buffer = [];
    var _length = 0;

    var _this = {};

    _this.getBuffer = function() {
      return _buffer;
    };

    _this.getAt = function(index) {
      var bufIndex = Math.floor(index / 8);
      return ( (_buffer[bufIndex] >>> (7 - index % 8) ) & 1) == 1;
    };

    _this.put = function(num, length) {
      for (var i = 0; i < length; i += 1) {
        _this.putBit( ( (num >>> (length - i - 1) ) & 1) == 1);
      }
    };

    _this.getLengthInBits = function() {
      return _length;
    };

    _this.putBit = function(bit) {

      var bufIndex = Math.floor(_length / 8);
      if (_buffer.length <= bufIndex) {
        _buffer.push(0);
      }

      if (bit) {
        _buffer[bufIndex] |= (0x80 >>> (_length % 8) );
      }

      _length += 1;
    };

    return _this;
  };

  //---------------------------------------------------------------------
  // qrNumber
  //---------------------------------------------------------------------

  var qrNumber = function(data) {

    var _mode = QRMode.MODE_NUMBER;
    var _data = data;

    var _this = {};

    _this.getMode = function() {
      return _mode;
    };

    _this.getLength = function(buffer) {
      return _data.length;
    };

    _this.write = function(buffer) {

      var data = _data;

      var i = 0;

      while (i + 2 < data.length) {
        buffer.put(strToNum(data.substring(i, i + 3) ), 10);
        i += 3;
      }

      if (i < data.length) {
        if (data.length - i == 1) {
          buffer.put(strToNum(data.substring(i, i + 1) ), 4);
        } else if (data.length - i == 2) {
          buffer.put(strToNum(data.substring(i, i + 2) ), 7);
        }
      }
    };

    var strToNum = function(s) {
      var num = 0;
      for (var i = 0; i < s.length; i += 1) {
        num = num * 10 + chatToNum(s.charAt(i) );
      }
      return num;
    };

    var chatToNum = function(c) {
      if ('0' <= c && c <= '9') {
        return c.charCodeAt(0) - '0'.charCodeAt(0);
      }
      throw 'illegal char :' + c;
    };

    return _this;
  };

  //---------------------------------------------------------------------
  // qrAlphaNum
  //---------------------------------------------------------------------

  var qrAlphaNum = function(data) {

    var _mode = QRMode.MODE_ALPHA_NUM;
    var _data = data;

    var _this = {};

    _this.getMode = function() {
      return _mode;
    };

    _this.getLength = function(buffer) {
      return _data.length;
    };

    _this.write = function(buffer) {

      var s = _data;

      var i = 0;

      while (i + 1 < s.length) {
        buffer.put(
          getCode(s.charAt(i) ) * 45 +
          getCode(s.charAt(i + 1) ), 11);
        i += 2;
      }

      if (i < s.length) {
        buffer.put(getCode(s.charAt(i) ), 6);
      }
    };

    var getCode = function(c) {

      if ('0' <= c && c <= '9') {
        return c.charCodeAt(0) - '0'.charCodeAt(0);
      } else if ('A' <= c && c <= 'Z') {
        return c.charCodeAt(0) - 'A'.charCodeAt(0) + 10;
      } else {
        switch (c) {
        case ' ' : return 36;
        case '$' : return 37;
        case '%' : return 38;
        case '*' : return 39;
        case '+' : return 40;
        case '-' : return 41;
        case '.' : return 42;
        case '/' : return 43;
        case ':' : return 44;
        default :
          throw 'illegal char :' + c;
        }
      }
    };

    return _this;
  };

  //---------------------------------------------------------------------
  // qr8BitByte
  //---------------------------------------------------------------------

  var qr8BitByte = function(data) {

    var _mode = QRMode.MODE_8BIT_BYTE;
    var _data = data;
    var _bytes = qrcode.stringToBytes(data);

    var _this = {};

    _this.getMode = function() {
      return _mode;
    };

    _this.getLength = function(buffer) {
      return _bytes.length;
    };

    _this.write = function(buffer) {
      for (var i = 0; i < _bytes.length; i += 1) {
        buffer.put(_bytes[i], 8);
      }
    };

    return _this;
  };

  //---------------------------------------------------------------------
  // qrKanji
  //---------------------------------------------------------------------

  var qrKanji = function(data) {

    var _mode = QRMode.MODE_KANJI;
    var _data = data;

    var stringToBytes = qrcode.stringToBytesFuncs['SJIS'];
    if (!stringToBytes) {
      throw 'sjis not supported.';
    }
    !function(c, code) {
      // self test for sjis support.
      var test = stringToBytes(c);
      if (test.length != 2 || ( (test[0] << 8) | test[1]) != code) {
        throw 'sjis not supported.';
      }
    }('\u53cb', 0x9746);

    var _bytes = stringToBytes(data);

    var _this = {};

    _this.getMode = function() {
      return _mode;
    };

    _this.getLength = function(buffer) {
      return ~~(_bytes.length / 2);
    };

    _this.write = function(buffer) {

      var data = _bytes;

      var i = 0;

      while (i + 1 < data.length) {

        var c = ( (0xff & data[i]) << 8) | (0xff & data[i + 1]);

        if (0x8140 <= c && c <= 0x9FFC) {
          c -= 0x8140;
        } else if (0xE040 <= c && c <= 0xEBBF) {
          c -= 0xC140;
        } else {
          throw 'illegal char at ' + (i + 1) + '/' + c;
        }

        c = ( (c >>> 8) & 0xff) * 0xC0 + (c & 0xff);

        buffer.put(c, 13);

        i += 2;
      }

      if (i < data.length) {
        throw 'illegal char at ' + (i + 1);
      }
    };

    return _this;
  };

  //=====================================================================
  // GIF Support etc.
  //

  //---------------------------------------------------------------------
  // byteArrayOutputStream
  //---------------------------------------------------------------------

  var byteArrayOutputStream = function() {

    var _bytes = [];

    var _this = {};

    _this.writeByte = function(b) {
      _bytes.push(b & 0xff);
    };

    _this.writeShort = function(i) {
      _this.writeByte(i);
      _this.writeByte(i >>> 8);
    };

    _this.writeBytes = function(b, off, len) {
      off = off || 0;
      len = len || b.length;
      for (var i = 0; i < len; i += 1) {
        _this.writeByte(b[i + off]);
      }
    };

    _this.writeString = function(s) {
      for (var i = 0; i < s.length; i += 1) {
        _this.writeByte(s.charCodeAt(i) );
      }
    };

    _this.toByteArray = function() {
      return _bytes;
    };

    _this.toString = function() {
      var s = '';
      s += '[';
      for (var i = 0; i < _bytes.length; i += 1) {
        if (i > 0) {
          s += ',';
        }
        s += _bytes[i];
      }
      s += ']';
      return s;
    };

    return _this;
  };

  //---------------------------------------------------------------------
  // base64EncodeOutputStream
  //---------------------------------------------------------------------

  var base64EncodeOutputStream = function() {

    var _buffer = 0;
    var _buflen = 0;
    var _length = 0;
    var _base64 = '';

    var _this = {};

    var writeEncoded = function(b) {
      _base64 += String.fromCharCode(encode(b & 0x3f) );
    };

    var encode = function(n) {
      if (n < 0) {
        // error.
      } else if (n < 26) {
        return 0x41 + n;
      } else if (n < 52) {
        return 0x61 + (n - 26);
      } else if (n < 62) {
        return 0x30 + (n - 52);
      } else if (n == 62) {
        return 0x2b;
      } else if (n == 63) {
        return 0x2f;
      }
      throw 'n:' + n;
    };

    _this.writeByte = function(n) {

      _buffer = (_buffer << 8) | (n & 0xff);
      _buflen += 8;
      _length += 1;

      while (_buflen >= 6) {
        writeEncoded(_buffer >>> (_buflen - 6) );
        _buflen -= 6;
      }
    };

    _this.flush = function() {

      if (_buflen > 0) {
        writeEncoded(_buffer << (6 - _buflen) );
        _buffer = 0;
        _buflen = 0;
      }

      if (_length % 3 != 0) {
        // padding
        var padlen = 3 - _length % 3;
        for (var i = 0; i < padlen; i += 1) {
          _base64 += '=';
        }
      }
    };

    _this.toString = function() {
      return _base64;
    };

    return _this;
  };

  //---------------------------------------------------------------------
  // base64DecodeInputStream
  //---------------------------------------------------------------------

  var base64DecodeInputStream = function(str) {

    var _str = str;
    var _pos = 0;
    var _buffer = 0;
    var _buflen = 0;

    var _this = {};

    _this.read = function() {

      while (_buflen < 8) {

        if (_pos >= _str.length) {
          if (_buflen == 0) {
            return -1;
          }
          throw 'unexpected end of file./' + _buflen;
        }

        var c = _str.charAt(_pos);
        _pos += 1;

        if (c == '=') {
          _buflen = 0;
          return -1;
        } else if (c.match(/^\s$/) ) {
          // ignore if whitespace.
          continue;
        }

        _buffer = (_buffer << 6) | decode(c.charCodeAt(0) );
        _buflen += 6;
      }

      var n = (_buffer >>> (_buflen - 8) ) & 0xff;
      _buflen -= 8;
      return n;
    };

    var decode = function(c) {
      if (0x41 <= c && c <= 0x5a) {
        return c - 0x41;
      } else if (0x61 <= c && c <= 0x7a) {
        return c - 0x61 + 26;
      } else if (0x30 <= c && c <= 0x39) {
        return c - 0x30 + 52;
      } else if (c == 0x2b) {
        return 62;
      } else if (c == 0x2f) {
        return 63;
      } else {
        throw 'c:' + c;
      }
    };

    return _this;
  };

  //---------------------------------------------------------------------
  // gifImage (B/W)
  //---------------------------------------------------------------------

  var gifImage = function(width, height) {

    var _width = width;
    var _height = height;
    var _data = new Array(width * height);

    var _this = {};

    _this.setPixel = function(x, y, pixel) {
      _data[y * _width + x] = pixel;
    };

    _this.write = function(out) {

      //---------------------------------
      // GIF Signature

      out.writeString('GIF87a');

      //---------------------------------
      // Screen Descriptor

      out.writeShort(_width);
      out.writeShort(_height);

      out.writeByte(0x80); // 2bit
      out.writeByte(0);
      out.writeByte(0);

      //---------------------------------
      // Global Color Map

      // black
      out.writeByte(0x00);
      out.writeByte(0x00);
      out.writeByte(0x00);

      // white
      out.writeByte(0xff);
      out.writeByte(0xff);
      out.writeByte(0xff);

      //---------------------------------
      // Image Descriptor

      out.writeString(',');
      out.writeShort(0);
      out.writeShort(0);
      out.writeShort(_width);
      out.writeShort(_height);
      out.writeByte(0);

      //---------------------------------
      // Local Color Map

      //---------------------------------
      // Raster Data

      var lzwMinCodeSize = 2;
      var raster = getLZWRaster(lzwMinCodeSize);

      out.writeByte(lzwMinCodeSize);

      var offset = 0;

      while (raster.length - offset > 255) {
        out.writeByte(255);
        out.writeBytes(raster, offset, 255);
        offset += 255;
      }

      out.writeByte(raster.length - offset);
      out.writeBytes(raster, offset, raster.length - offset);
      out.writeByte(0x00);

      //---------------------------------
      // GIF Terminator
      out.writeString(';');
    };

    var bitOutputStream = function(out) {

      var _out = out;
      var _bitLength = 0;
      var _bitBuffer = 0;

      var _this = {};

      _this.write = function(data, length) {

        if ( (data >>> length) != 0) {
          throw 'length over';
        }

        while (_bitLength + length >= 8) {
          _out.writeByte(0xff & ( (data << _bitLength) | _bitBuffer) );
          length -= (8 - _bitLength);
          data >>>= (8 - _bitLength);
          _bitBuffer = 0;
          _bitLength = 0;
        }

        _bitBuffer = (data << _bitLength) | _bitBuffer;
        _bitLength = _bitLength + length;
      };

      _this.flush = function() {
        if (_bitLength > 0) {
          _out.writeByte(_bitBuffer);
        }
      };

      return _this;
    };

    var getLZWRaster = function(lzwMinCodeSize) {

      var clearCode = 1 << lzwMinCodeSize;
      var endCode = (1 << lzwMinCodeSize) + 1;
      var bitLength = lzwMinCodeSize + 1;

      // Setup LZWTable
      var table = lzwTable();

      for (var i = 0; i < clearCode; i += 1) {
        table.add(String.fromCharCode(i) );
      }
      table.add(String.fromCharCode(clearCode) );
      table.add(String.fromCharCode(endCode) );

      var byteOut = byteArrayOutputStream();
      var bitOut = bitOutputStream(byteOut);

      // clear code
      bitOut.write(clearCode, bitLength);

      var dataIndex = 0;

      var s = String.fromCharCode(_data[dataIndex]);
      dataIndex += 1;

      while (dataIndex < _data.length) {

        var c = String.fromCharCode(_data[dataIndex]);
        dataIndex += 1;

        if (table.contains(s + c) ) {

          s = s + c;

        } else {

          bitOut.write(table.indexOf(s), bitLength);

          if (table.size() < 0xfff) {

            if (table.size() == (1 << bitLength) ) {
              bitLength += 1;
            }

            table.add(s + c);
          }

          s = c;
        }
      }

      bitOut.write(table.indexOf(s), bitLength);

      // end code
      bitOut.write(endCode, bitLength);

      bitOut.flush();

      return byteOut.toByteArray();
    };

    var lzwTable = function() {

      var _map = {};
      var _size = 0;

      var _this = {};

      _this.add = function(key) {
        if (_this.contains(key) ) {
          throw 'dup key:' + key;
        }
        _map[key] = _size;
        _size += 1;
      };

      _this.size = function() {
        return _size;
      };

      _this.indexOf = function(key) {
        return _map[key];
      };

      _this.contains = function(key) {
        return typeof _map[key] != 'undefined';
      };

      return _this;
    };

    return _this;
  };

  var createDataURL = function(width, height, getPixel) {
    var gif = gifImage(width, height);
    for (var y = 0; y < height; y += 1) {
      for (var x = 0; x < width; x += 1) {
        gif.setPixel(x, y, getPixel(x, y) );
      }
    }

    var b = byteArrayOutputStream();
    gif.write(b);

    var base64 = base64EncodeOutputStream();
    var bytes = b.toByteArray();
    for (var i = 0; i < bytes.length; i += 1) {
      base64.writeByte(bytes[i]);
    }
    base64.flush();

    return 'data:image/gif;base64,' + base64;
  };

  //---------------------------------------------------------------------
  // returns qrcode function.

  return qrcode;
}();

// multibyte support
!function() {

  qrcode.stringToBytesFuncs['UTF-8'] = function(s) {
    // http://stackoverflow.com/questions/18729405/how-to-convert-utf8-string-to-byte-array
    function toUTF8Array(str) {
      var utf8 = [];
      for (var i=0; i < str.length; i++) {
        var charcode = str.charCodeAt(i);
        if (charcode < 0x80) utf8.push(charcode);
        else if (charcode < 0x800) {
          utf8.push(0xc0 | (charcode >> 6),
              0x80 | (charcode & 0x3f));
        }
        else if (charcode < 0xd800 || charcode >= 0xe000) {
          utf8.push(0xe0 | (charcode >> 12),
              0x80 | ((charcode>>6) & 0x3f),
              0x80 | (charcode & 0x3f));
        }
        // surrogate pair
        else {
          i++;
          // UTF-16 encodes 0x10000-0x10FFFF by
          // subtracting 0x10000 and splitting the
          // 20 bits of 0x0-0xFFFFF into two halves
          charcode = 0x10000 + (((charcode & 0x3ff)<<10)
            | (str.charCodeAt(i) & 0x3ff));
          utf8.push(0xf0 | (charcode >>18),
              0x80 | ((charcode>>12) & 0x3f),
              0x80 | ((charcode>>6) & 0x3f),
              0x80 | (charcode & 0x3f));
        }
      }
      return utf8;
    }
    return toUTF8Array(s);
  };

}();

return qrcode;
})();
const csrf = document.querySelector('meta[name="csrf-token"]').content;
const $ = (selector) => document.querySelector(selector);
let expiryTarget = null;

const words = {
  tr: {
    liveSpeed: "Anlık VPN hızı",
    speedDownload: "İndirme",
    speedUpload: "Yükleme",
    speedSampling: "Ölçülüyor…",
    speedUnavailable: "Sayaç verisi yok",
    speedWindow: "Son {seconds} sn ortalaması",
    lastReportedModel: "Son bildirilen: {model}",
    cpuMetricHint: "{count} mantıksal işlemci",
    cpuUsage: "CPU kullanımı",
    cpuAverage: "{seconds} sn ortalaması",
    activeUsers: "Aktif kullanıcılar",
    activeMetricHint: "Süresi geçmemiş açık hesaplar",
    onlineNow: "Şu an çevrimiçi",
    totalKeys: "Toplam anahtar",
    totalLiveSpeed: "Toplam VPN hızı",
    partialSpeed: "Kısmi ölçüm",
    refreshCustomers: "Müşteri listesini yenile",
    customersRefreshed: "Müşteri listesi yenilendi.",
    moreActions: "Diğer işlemler",
    dataUsage: "Veri kullanımı",
    memoryUsage: "RAM kullanımı",
    sessionsCount: "{count} açık oturum",
    liveTrafficMetric: "Açık oturumlar: {traffic}",
    memoryMetricHint: "{total} toplam · %{percent} kullanım",
    customerList: "Müşteri listesi",
    sharedProfile: "Ortak kurulum linki",
    sharedProfileNote: "Müşteriler bu sayfadan profili AnyConnect’e ekleyip kendi VPN hesabıyla bağlanır.",
    copySharedProfile: "Linki kopyala",
    sharedProfileCopied: "Ortak kurulum linki kopyalandı.",
    personalSetup: "Kişisel linki kopyala",
    personalSetupCopied: "Kişisel kurulum linki kopyalandı.",
    setupPasswordMissing: "Kişisel linkte parola eksik. Şifre bölümünde mevcut parolayı yeniden kaydet veya yeni bir parola belirle. Ardından yeni linki kopyala.",
    passwordSetupUpdated: "VPN parolası güncellendi. Yeni kişisel linki kopyalayabilirsin.",
    clipboardUnavailable: "Tarayıcı panoya yazamadı.",
    deleteAccount: "Hesabı sil",
    disableAccount: "Hesabı durdur",
    editVpnPassword: "VPN şifresini değiştir",
    credentialsTitle: "Müşteri giriş bilgileri",
    closeModal: "Kapat",
    accountState: "Hesap durumu",
    lastConnect: "Son bağlantı",
    lastDisconnect: "Son ayrılma",
    noSessionRecord: "Henüz kayıt yok",
    reportedDevices: "Bildirilen cihazlar",
    modelNotReported: "Model bilgisi gelmedi",
    deviceModelFromSetup: "Kurulum sayfasından algılandı",
    sessionLimitLabel: "{count} / {limit} açık oturum",
    installedVersion: "Kurulu sürüm v{version}",
    stageQueued: "Güncelleme başlatılıyor…",
    stageChecking: "Yeni sürüm kontrol ediliyor",
    stageDownloading: "Paket indiriliyor",
    stageValidating: "Paket doğrulanıyor",
    stageInstalling: "Dosyalar kuruluyor",
    stageRestarting: "Panel yeniden başlatılıyor",
    stageHealth: "Panelin açıldığı doğrulanıyor",
    stageRollback: "Önceki sürüme dönülüyor…",
    updateStep: "Aşama {step}/{total} · {label}",
    updateInstalled: "Güncelleme tamamlandı · v{version}",
    updateFailedGeneric: "Güncelleme tamamlanamadı.",
    updateInterrupted: "Güncelleme yarıda kaldı. Durumu kontrol et.",
    updateReconnecting: "Panele yeniden bağlanılıyor…",
    defaultDns: "Varsayılan VPN DNS’ini uygula",
    defaultDnsHelp: "1.1.1.1 ve 8.8.8.8 VPS’ten test edilir. Yalnızca yanıt veren adresler kaydedilir.",
    checkedAt: "Son kontrol: {time}",
    dnsNoResponse: "Yanıt yok",
    repairDns: "VPN DNS’ini onar",
    dnsRepairHint: "En az bir VPN DNS adresi yanıt vermiyor. Onarım yanıt veren adresleri kaydeder. Ardından VPN’e yeniden bağlan.",
    repairWhatsAppDns: "WhatsApp medya DNS’ini onar",
    whatsappDns: "WhatsApp medya DNS’i",
    whatsappTls: "WhatsApp medya TLS erişimi · VPS",
    dnsRepaired: "Çalışan DNS kaydedildi: {servers}. VPN’e yeniden bağlan.",
    dnsAlreadyWorks: "Mevcut DNS yanıt veriyor: {servers}.",
    dnsUnchanged: "DNS adresleri zaten kayıtlı.",
    searchCustomers: "Müşteri ara",
    connection: "Bağlantı",
    allCustomers: "Tüm müşteriler",
    online: "Çevrimiçi",
    offline: "Çevrimdışı",
    remaining: "Kalan süre",
    traffic: "VPN trafiği",
    noMatchingCustomers: "Aramana uyan müşteri yok.",
    daysHours: "{days} gün {hours} sa",
    hoursMinutes: "{hours} sa {minutes} dk",
    minutesOnly: "{minutes} dk",
    connectedNow: "Şu an {count} müşteri bağlı",
    telemetryUnavailable: "Anlık durum alınamadı",
    liveOnly: "Yalnızca açık oturumlar",
    panelUpdate: "Panel güncellemesi",
    checkingUpdate: "Sürüm kontrol ediliyor…",
    checkUpdate: "Sürümü kontrol et",
    installUpdate: "Güncellemeyi yükle",
    retryUpdate: "Güncellemeyi yeniden dene",
    updateBanner: "↑ v{version} hazır",
    updateRunning: "Güncelleme yükleniyor. Panel kısa süreliğine yeniden başlayabilir.",
    updateFailed: "v{version} güncellemesi tamamlanamadı.",
    releaseInfo: "Kurulu v{current} · Test edilmiş kararlı sürüm v{latest}",
    upToDate: "Panel güncel · v{version}",
    releaseUnavailable: "Kurulu v{version} · Kararlı sürüm doğrulanamadı.",
    updateTimeout: "Güncelleme sonucu henüz alınamadı. Ayarlar’dan tekrar kontrol et.",
    diagnostics: "VPN bağlantı teşhisi",
    diagnosticsHint: "Bu bölüm rota, NAT, DNS ve boşta mobil bağlantı ayarlarını sunucuda kontrol eder; telefondaki gerçek hızı ölçmez.",
    runDiagnostics: "Bağlantıyı test et",
    repairNetwork: "VPN trafiğini onar",
    testForwarding: "IPv4 yönlendirme",
    testRoute: "VPN varsayılan rotası",
    testNat: "NAT, UDP iletimi ve TCP paket boyutu",
    testMobileDpd: "Mobil boşta bağlantı denetimi",
    testTcpFallback: "UDP takılırsa TCP’ye geçiş",
    testKeepalive: "Boşta bağlantıyı açık tutma",
    disconnectSession: "Oturumu kapat",
    confirmDisconnectSession: "“{user}” müşterisinin açık VPN oturumları kapatılsın mı?",
    sessionDisconnected: "Müşteri oturumu kapatıldı.",
    sessionResetQueued: "Oturumu kapatma isteği node’a sıraya alındı.",
    noSessionToReset: "Kapatılabilecek açık oturum bulunamadı.",
    sessionResetUnavailable: "Bazı sunuculardaki oturumlar doğrulanamadı.",
    testDns: "VPN DNS sunucusu",
    testHttps: "VPS HTTPS erişimi",
    testUdp: "VPN UDP dinleyicisi",
    testOk: "Sağlam",
    testFail: "Kontrol et",
    repairDone: "VPN trafik ve mobil yeniden bağlanma ayarları uygulandı. Gerekirse müşteriler yeniden bağlansın.",
    confirmRepair: "VPN ayarları onarılacak. VPN servisi yeniden başlarsa bağlı müşterilerin bağlantısı kısa süre kesilebilir. Devam edilsin mi?",
    panelName:'ANYCONNECT PANELİ',overview:'Genel bakış',customers:'Müşteriler',settings:'Ayarlar',activity:'Hareketler',panelVersion:'Panel sürümü',logout:'Çıkış yap',controlCenter:'KONTROL MERKEZİ',language:'Dil',lightTheme:'Açık tema',darkTheme:'Koyu tema',serverStatus:'SUNUCU DURUMU',loading:'Yükleniyor',checkingService:'Servis kontrol ediliyor',customerAccounts:'MÜŞTERİ HESAPLARI',activeAndDisabled:'Aktif ve devre dışı hesaplar',vpnAddress:'VPN ADRESİ',connectionPort:'Bağlantı portu:',domainWarning:'VPN alan adı sertifika ayarlarından bulunamadı. Profil URL’leri çalışmayabilir; kurulum betiğini aynı VPN alan adıyla güncelle.',authWarning:'VPN kullanıcı dosyası',authWarningEnd:'bulunamadı. Panelde oluşturulan hesaplar bağlanamayabilir.',accessManagement:'ERİŞİM YÖNETİMİ',addCustomer:'＋ Müşteri ekle',username:'Kullanıcı adı',vpnPassword:'VPN şifresi',passwordPlaceholder:'İstediğin parolayı yaz veya üret',generatePassword:'Güvenli şifre üret',deviceLimit:'Eşzamanlı cihaz sınırı',deviceLimitShort:'CİHAZ SINIRI',device1:'1 cihaz',device2:'2 cihaz',device3:'3 cihaz',device4:'4 cihaz',subscriptionTerm:'Abonelik süresi',byDays:'Gün sayısı',specificDate:'Bitiş tarihi',unlimited:'Sınırsız',days:'Gün',expiryDate:'Bitiş tarihi',createCustomer:'Müşteri oluştur',cancel:'Vazgeç',status:'DURUM',expiry:'BİTİŞ TARİHİ',profile:'ANYCONNECT PROFİLİ',actions:'İŞLEMLER',customersLoading:'Müşteriler yükleniyor…',serverSettings:'SUNUCU YAPILANDIRMASI',dnsNote:'DNS kaydı VPN servisini yeniden başlatır',subscriptionAndServers:'Sabit abonelik ve VPN sunucuları',subscriptionNote:'Bu adres ortak ve kişisel kurulum linklerinde kullanılır. XML, seçtiğin aktif VPN sunucusunu önce, yedeği sonra gösterir.',subscriptionBase:'Ana abonelik adresi',subscriptionRequired:'Müşteri oluşturmadan önce Ayarlar bölümünde ana abonelik adresini kaydet.',subscriptionExample:'Örnek: https://sub.example.com. HTTPS kullanan Fly.io gibi bir ters proxy adresi de girebilirsin.',primaryVpn:'Birincil VPN domain/IP',backupVpn:'Yedek VPN domain/IP',hostPlaceholder:'vpn.example.com veya IP',backupPlaceholder:'Yedek domain veya IP',port:'Port',backupPort:'Yedek port',activeServer:'Profilde ilk gösterilecek sunucu',primary:'Birincil',backup:'Yedek',saveServers:'Abonelik ve sunucuları kaydet',dnsServers:'DNS sunucuları',dnsHelp:'Her satıra bir IPv4 veya IPv6 adresi yaz',saveDns:'DNS ayarını kaydet',vpnService:'VPN servisi',serviceCheckNote:'Yeniden başlatmadan önce yapılandırmayı kontrol edebilirsin.',checkConfig:'Yapılandırmayı kontrol et',restartVpn:'VPN’i yeniden başlat',changePanelPassword:'Panel şifresini değiştir',currentPassword:'Mevcut panel şifresi',newPassword:'Yeni şifre',newPasswordPlaceholder:'İstediğin parolayı gir',updatePanelPassword:'Panel şifresini güncelle',adminActions:'YÖNETİCİ EYLEMLERİ',recentActivity:'Son hareketler',refresh:'Yenile',activityLoading:'Hareketler yükleniyor…',vpnLogs:'VPN servis günlükleri',chooseExpiry:'Süreyi nasıl belirlemek istiyorsun?',save:'Kaydet',unlimitedDate:'Sınırsız',unknown:'Bilinmiyor',serviceStartUnknown:'Başlangıç zamanı alınamadı',notConfigured:'Ayarlanmamış',noLogs:'Henüz kayıt yok.',noCustomers:'Henüz müşteri yok. İlk hesabı ekleyebilirsin.',noActivity:'Henüz yönetici hareketi yok.',done:'İşlem tamamlandı',active:'Aktif',expired:'Süresi doldu',disabled:'Devre dışı',stop:'Durdur',extend:'Süreyi uzat',enable:'Etkinleştir',unavailable:'Kullanılamıyor',term:'Süre',deviceLimitAction:'Cihaz sınırı',password:'Şifre',delete:'Sil',daysPrompt:'Aynı anda izin verilen cihaz sayısı (1-10):',limitInvalid:'Cihaz sınırı 1 ile 10 arasında olmalı.',confirmDelete:'“{user}” hesabı silinsin mi?',confirmDisable:'“{user}” hesabı devre dışı bırakılsın mı?',confirmRestart:'VPN servisi yeniden başlatılsın mı? Bağlı kullanıcıların bağlantısı kesilir.',passwordPrompt:'{user} için yeni VPN şifresi:',passwordInvalid:'Şifre boş olamaz; en fazla 128 karakter olabilir.',expiryInvalid:'Süre 1–3650 gün arasında olmalı.',dateRequired:'Bir bitiş tarihi seç.',createdCopied:'Müşteri eklendi. Giriş bilgileri ve profili panoya kopyalandı.',customerAdded:'Müşteri eklendi.',limitUpdated:'Eşzamanlı cihaz sınırı güncellendi.',customerDeleted:'Müşteri silindi.',enabledToast:'Hesap etkinleştirildi.',disabledToast:'Hesap durduruldu.',expiryUpdated:'Abonelik süresi güncellendi.',passwordUpdated:'VPN şifresi güncellendi.',dnsSaved:'DNS ayarları kaydedildi.',serversSaved:'Abonelik ve sunucular kaydedildi.',configValid:'Yapılandırma geçerli.',vpnRestarted:'VPN servisi yeniden başlatıldı.',creating:'Oluşturuluyor…',unlimitedTerm:'Sınırsız',expiryTitle:'Abonelik süresi: {user}',unnamed:'Kullanıcı',copyCredentials:'Kullanıcı adı: {user}\nVPN şifresi: {password}\nEşzamanlı cihaz sınırı: {limit}\nKişisel AnyConnect kurulum linki: {url}',eventAdd:'Müşteri oluşturuldu',eventDelete:'Müşteri silindi',eventDisable:'Müşteri durduruldu',eventEnable:'Müşteri etkinleştirildi',eventExpiry:'Abonelik süresi güncellendi',eventPassword:'VPN parolası yenilendi',eventDns:'DNS ayarları değiştirildi',eventRestart:'VPN servisi yeniden başlatıldı',eventNetwork:'Abonelik ve VPN uçları güncellendi'
  },
  ru: {
    liveSpeed: "Текущая скорость VPN",
    speedDownload: "Скачивание",
    speedUpload: "Отдача",
    speedSampling: "Измерение…",
    speedUnavailable: "Нет данных счётчика",
    speedWindow: "Среднее за последние {seconds} с",
    lastReportedModel: "Последняя известная модель: {model}",
    cpuMetricHint: "Логических ЦП: {count}",
    cpuUsage: "Нагрузка ЦП",
    cpuAverage: "В среднем за {seconds} с",
    activeUsers: "Активные пользователи",
    activeMetricHint: "Действующие учётные записи",
    onlineNow: "Сейчас в сети",
    totalKeys: "Всего ключей",
    totalLiveSpeed: "Общая скорость VPN",
    partialSpeed: "Частичное измерение",
    refreshCustomers: "Обновить список клиентов",
    customersRefreshed: "Список клиентов обновлён.",
    moreActions: "Другие действия",
    dataUsage: "Использование трафика",
    memoryUsage: "Использование ОЗУ",
    sessionsCount: "Активных сеансов: {count}",
    liveTrafficMetric: "Открытые сеансы: {traffic}",
    memoryMetricHint: "Всего {total} · занято {percent}%",
    customerList: "Список клиентов",
    sharedProfile: "Общая ссылка для настройки",
    sharedProfileNote: "Клиенты добавляют профиль с этой страницы и подключаются со своими данными VPN.",
    copySharedProfile: "Скопировать ссылку",
    sharedProfileCopied: "Общая ссылка для настройки скопирована.",
    personalSetup: "Скопировать личную ссылку",
    personalSetupCopied: "Личная ссылка для настройки скопирована.",
    setupPasswordMissing: "Пароль в личной ссылке отсутствует. Сохраните текущий пароль в разделе «Пароль» или задайте новый. Затем скопируйте новую ссылку.",
    passwordSetupUpdated: "Пароль VPN изменён. Скопируйте новую личную ссылку.",
    clipboardUnavailable: "Браузер не смог записать данные в буфер обмена.",
    deleteAccount: "Удалить аккаунт",
    disableAccount: "Отключить аккаунт",
    editVpnPassword: "Изменить пароль VPN",
    credentialsTitle: "Данные для входа клиента",
    closeModal: "Закрыть",
    accountState: "Статус учётной записи",
    lastConnect: "Последнее подключение",
    lastDisconnect: "Последнее отключение",
    noSessionRecord: "Сеансы не записаны",
    reportedDevices: "Данные об устройствах",
    modelNotReported: "Модель не сообщена",
    deviceModelFromSetup: "Определено по странице настройки",
    sessionLimitLabel: "Активные сеансы: {count} / {limit}",
    installedVersion: "Установленная версия v{version}",
    stageQueued: "Запуск обновления…",
    stageChecking: "Проверка новой версии",
    stageDownloading: "Загрузка пакета",
    stageValidating: "Проверка пакета",
    stageInstalling: "Установка файлов",
    stageRestarting: "Перезапуск панели",
    stageHealth: "Проверка запуска панели",
    stageRollback: "Восстановление предыдущей версии…",
    updateStep: "Этап {step}/{total} · {label}",
    updateInstalled: "Обновление завершено · v{version}",
    updateFailedGeneric: "Не удалось завершить обновление.",
    updateInterrupted: "Обновление прервано. Проверьте его состояние.",
    updateReconnecting: "Подключение к панели…",
    defaultDns: "Применить DNS VPN по умолчанию",
    defaultDnsHelp: "VPS проверяет 1.1.1.1 и 8.8.8.8. Сохраняются только те серверы, которые ответили.",
    checkedAt: "Последняя проверка: {time}",
    dnsNoResponse: "Нет ответа",
    repairDns: "Исправить DNS VPN",
    dnsRepairHint: "Один или несколько DNS-серверов VPN не отвечают. Исправление сохраняет рабочие адреса. Затем переподключитесь к VPN.",
    repairWhatsAppDns: "Исправить DNS для медиа WhatsApp",
    whatsappDns: "DNS медиа WhatsApp",
    whatsappTls: "TLS для медиа WhatsApp · VPS",
    dnsRepaired: "Рабочие DNS сохранены: {servers}. Переподключитесь к VPN.",
    dnsAlreadyWorks: "Текущий DNS отвечает: {servers}.",
    dnsUnchanged: "Эти DNS-адреса уже сохранены.",
    searchCustomers: "Поиск клиентов",
    connection: "Подключение",
    allCustomers: "Все клиенты",
    online: "В сети",
    offline: "Не в сети",
    remaining: "Оставшееся время",
    traffic: "Трафик VPN",
    noMatchingCustomers: "Клиенты не найдены.",
    daysHours: "{days} дн. {hours} ч",
    hoursMinutes: "{hours} ч {minutes} мин",
    minutesOnly: "{minutes} мин",
    connectedNow: "Клиентов в сети: {count}",
    telemetryUnavailable: "Нет данных о подключениях",
    liveOnly: "Только активные сеансы",
    panelUpdate: "Обновление панели",
    checkingUpdate: "Проверка обновлений…",
    checkUpdate: "Проверить версию",
    installUpdate: "Установить обновление",
    retryUpdate: "Повторить обновление",
    updateBanner: "↑ Доступна v{version}",
    updateRunning: "Установка обновления. Панель может ненадолго перезапуститься.",
    updateFailed: "Не удалось завершить обновление до v{version}.",
    releaseInfo: "Установлена v{current} · Проверенная стабильная версия v{latest}",
    upToDate: "Установлена актуальная версия · v{version}",
    releaseUnavailable: "Установлена v{version} · Не удалось проверить стабильную версию.",
    updateTimeout: "Результат ещё недоступен. Проверьте позже в настройках.",
    diagnostics: "Диагностика VPN",
    diagnosticsHint: "Проверяются маршрутизация, NAT, DNS и поддержание мобильного VPN при простое на VPS; скорость телефона не измеряется.",
    runDiagnostics: "Проверить подключение",
    repairNetwork: "Исправить VPN-трафик",
    testForwarding: "Пересылка IPv4",
    testRoute: "Маршрут VPN по умолчанию",
    testNat: "NAT, пересылка UDP и размер пакета TCP",
    testMobileDpd: "Проверка простоя мобильного VPN",
    testTcpFallback: "Переход на TCP при сбое UDP",
    testKeepalive: "Поддержание соединения в простое",
    disconnectSession: "Завершить сеанс",
    confirmDisconnectSession: "Завершить активные VPN-сеансы клиента «{user}»?",
    sessionDisconnected: "Сеанс клиента завершён.",
    sessionResetQueued: "Узел получил запрос в очередь на завершение сеанса.",
    noSessionToReset: "Активных сеансов для завершения не найдено.",
    sessionResetUnavailable: "Не удалось проверить сеансы на некоторых серверах.",
    testDns: "DNS-сервер VPN",
    testHttps: "Доступ к HTTPS с VPS",
    testUdp: "Порт UDP VPN",
    testOk: "Работает",
    testFail: "Проверить",
    repairDone: "Настройки трафика и переподключения VPN применены. При необходимости клиентам нужно подключиться заново.",
    confirmRepair: "Настройки VPN будут исправлены. Если служба VPN перезапустится, активные подключения ненадолго прервутся. Продолжить?",
    panelName:'ПАНЕЛЬ ANYCONNECT',overview:'Обзор',customers:'Клиенты',settings:'Настройки',activity:'События',panelVersion:'Версия панели',logout:'Выйти',controlCenter:'ЦЕНТР УПРАВЛЕНИЯ',language:'Язык',lightTheme:'Светлая тема',darkTheme:'Тёмная тема',serverStatus:'СОСТОЯНИЕ СЕРВЕРА',loading:'Загрузка',checkingService:'Проверяем службу',customerAccounts:'АККАУНТЫ КЛИЕНТОВ',activeAndDisabled:'Активные и отключённые аккаунты',vpnAddress:'АДРЕС VPN',connectionPort:'Порт подключения:',domainWarning:'Домен VPN не найден в настройках сертификата. Ссылки профилей могут не работать; обновите установщик с тем же доменом VPN.',authWarning:'Файл пользователей VPN',authWarningEnd:'не найден. Созданные в панели аккаунты могут не подключаться.',accessManagement:'УПРАВЛЕНИЕ ДОСТУПОМ',addCustomer:'＋ Добавить клиента',username:'Имя пользователя',vpnPassword:'Пароль VPN',passwordPlaceholder:'Введите пароль или сгенерируйте его',generatePassword:'Создать надёжный пароль',deviceLimit:'Лимит одновременных устройств',deviceLimitShort:'ЛИМИТ УСТРОЙСТВ',device1:'1 устройство',device2:'2 устройства',device3:'3 устройства',device4:'4 устройства',subscriptionTerm:'Срок подписки',byDays:'Количество дней',specificDate:'Дата окончания',unlimited:'Без ограничений',days:'Дни',expiryDate:'Дата окончания',createCustomer:'Создать клиента',cancel:'Отмена',status:'СТАТУС',expiry:'ДАТА ОКОНЧАНИЯ',profile:'ПРОФИЛЬ ANYCONNECT',actions:'ДЕЙСТВИЯ',customersLoading:'Загрузка клиентов…',serverSettings:'НАСТРОЙКИ СЕРВЕРА',dnsNote:'Изменение DNS перезапустит службу VPN',subscriptionAndServers:'Постоянная подписка и серверы VPN',subscriptionNote:'Этот адрес используется в общих и личных ссылках настройки. В XML сначала указан активный VPN-сервер, затем резервный.',subscriptionBase:'Основной адрес подписки',subscriptionRequired:'Перед созданием клиента сохраните основной адрес подписки в настройках',subscriptionExample:'Пример: https://sub.example.com. Можно указать HTTPS-адрес обратного прокси, например Fly.io.',primaryVpn:'Основной домен/IP VPN',backupVpn:'Резервный домен/IP VPN',hostPlaceholder:'vpn.example.com или IP',backupPlaceholder:'Резервный домен или IP',port:'Порт',backupPort:'Резервный порт',activeServer:'Первый сервер в профиле',primary:'Основной',backup:'Резервный',saveServers:'Сохранить подписку и серверы',dnsServers:'DNS-серверы',dnsHelp:'Укажите по одному IPv4 или IPv6 адресу в строке',saveDns:'Сохранить DNS',vpnService:'Служба VPN',serviceCheckNote:'Перед перезапуском можно проверить конфигурацию.',checkConfig:'Проверить конфигурацию',restartVpn:'Перезапустить VPN',changePanelPassword:'Изменить пароль панели',currentPassword:'Текущий пароль панели',newPassword:'Новый пароль',newPasswordPlaceholder:'Введите новый пароль',updatePanelPassword:'Обновить пароль панели',adminActions:'ДЕЙСТВИЯ АДМИНИСТРАТОРА',recentActivity:'Последние события',refresh:'Обновить',activityLoading:'Загрузка событий…',vpnLogs:'Журнал службы VPN',chooseExpiry:'Как задать срок?',save:'Сохранить',unlimitedDate:'Без ограничений',unknown:'Неизвестно',serviceStartUnknown:'Время запуска недоступно',notConfigured:'Не настроено',noLogs:'Записей пока нет.',noCustomers:'Клиентов пока нет. Создайте первый аккаунт.',noActivity:'Действий администратора пока нет.',done:'Выполнено',active:'Активен',expired:'Срок истёк',disabled:'Отключён',stop:'Отключить',extend:'Продлить',enable:'Включить',unavailable:'Недоступно',term:'Срок',deviceLimitAction:'Лимит устройств',password:'Пароль',delete:'Удалить',daysPrompt:'Количество одновременных устройств (1–10):',limitInvalid:'Лимит устройств должен быть от 1 до 10.',confirmDelete:'Удалить аккаунт «{user}»?',confirmDisable:'Отключить аккаунт «{user}»?',confirmRestart:'Перезапустить VPN? Подключённые клиенты отключатся.',passwordPrompt:'Новый пароль VPN для {user}:',passwordInvalid:'Пароль не может быть пустым и должен содержать не более 128 символов.',expiryInvalid:'Срок должен быть от 1 до 3650 дней.',dateRequired:'Выберите дату окончания.',createdCopied:'Клиент создан. Данные для входа и профиль скопированы.',customerAdded:'Клиент добавлен.',limitUpdated:'Лимит одновременных устройств обновлён.',customerDeleted:'Клиент удалён.',enabledToast:'Аккаунт включён.',disabledToast:'Аккаунт отключён.',expiryUpdated:'Срок подписки обновлён.',passwordUpdated:'Пароль VPN обновлён.',dnsSaved:'Настройки DNS сохранены.',serversSaved:'Подписка и серверы сохранены.',configValid:'Конфигурация корректна.',vpnRestarted:'Служба VPN перезапущена.',creating:'Создание…',unlimitedTerm:'Без ограничений',expiryTitle:'Срок подписки: {user}',unnamed:'Пользователь',copyCredentials:'Имя пользователя: {user}\nПароль VPN: {password}\nЛимит одновременных устройств: {limit}\nЛичная ссылка для настройки AnyConnect: {url}',eventAdd:'Создан клиент',eventDelete:'Клиент удалён',eventDisable:'Клиент отключён',eventEnable:'Клиент включён',eventExpiry:'Срок подписки обновлён',eventPassword:'Пароль VPN обновлён',eventDns:'Настройки DNS изменены',eventRestart:'Служба VPN перезапущена',eventNetwork:'Обновлены подписка и VPN-серверы'
  },
  en: {
    liveSpeed: "Current VPN speed",
    speedDownload: "Download",
    speedUpload: "Upload",
    speedSampling: "Measuring…",
    speedUnavailable: "Counters unavailable",
    speedWindow: "Average over the last {seconds}s",
    lastReportedModel: "Last reported: {model}",
    cpuMetricHint: "{count} logical CPUs",
    cpuUsage: "CPU usage",
    cpuAverage: "{seconds}s average",
    activeUsers: "Active users",
    activeMetricHint: "Enabled accounts within their term",
    onlineNow: "Online now",
    totalKeys: "Total keys",
    totalLiveSpeed: "Total VPN speed",
    partialSpeed: "Partial measurement",
    refreshCustomers: "Refresh customer list",
    customersRefreshed: "Customer list refreshed.",
    moreActions: "More actions",
    dataUsage: "Data usage",
    memoryUsage: "RAM usage",
    sessionsCount: "{count} live sessions",
    liveTrafficMetric: "Live sessions: {traffic}",
    memoryMetricHint: "{total} total · {percent}% used",
    customerList: "Customer list",
    sharedProfile: "Shared setup link",
    sharedProfileNote: "Customers add the profile from this page and sign in with their own VPN account.",
    copySharedProfile: "Copy link",
    sharedProfileCopied: "Shared setup link copied.",
    personalSetup: "Copy personal link",
    personalSetupCopied: "Personal setup link copied.",
    setupPasswordMissing: "The password is missing from the personal link. Use Password to save the current password again or set a new one. Then copy the new link.",
    passwordSetupUpdated: "VPN password updated. Copy the new personal setup link.",
    clipboardUnavailable: "The browser could not write to the clipboard.",
    deleteAccount: "Delete account",
    disableAccount: "Disable account",
    editVpnPassword: "Change VPN password",
    credentialsTitle: "Customer login details",
    closeModal: "Close",
    accountState: "Account status",
    lastConnect: "Last connection",
    lastDisconnect: "Last disconnect",
    noSessionRecord: "No recorded session",
    reportedDevices: "Reported devices",
    modelNotReported: "Model not reported",
    deviceModelFromSetup: "Detected from the setup page",
    sessionLimitLabel: "{count} / {limit} live sessions",
    installedVersion: "Installed version v{version}",
    stageQueued: "Starting the update…",
    stageChecking: "Checking the new version",
    stageDownloading: "Downloading the package",
    stageValidating: "Validating the package",
    stageInstalling: "Installing files",
    stageRestarting: "Restarting the panel",
    stageHealth: "Verifying the panel is online",
    stageRollback: "Restoring the previous version…",
    updateStep: "Step {step}/{total} · {label}",
    updateInstalled: "Update complete · v{version}",
    updateFailedGeneric: "The update did not complete.",
    updateInterrupted: "The update was interrupted. Check its status.",
    updateReconnecting: "Reconnecting to the panel…",
    defaultDns: "Apply default VPN DNS",
    defaultDnsHelp: "The VPS tests 1.1.1.1 and 8.8.8.8. Only resolvers that respond are saved.",
    checkedAt: "Last checked: {time}",
    dnsNoResponse: "No response",
    repairDns: "Repair VPN DNS",
    dnsRepairHint: "At least one VPN DNS resolver did not respond. Repair saves working resolvers. Reconnect to the VPN afterwards.",
    repairWhatsAppDns: "Repair WhatsApp media DNS",
    whatsappDns: "WhatsApp media DNS",
    whatsappTls: "WhatsApp media TLS · VPS",
    dnsRepaired: "Working DNS saved: {servers}. Reconnect to the VPN.",
    dnsAlreadyWorks: "The configured DNS responds: {servers}.",
    dnsUnchanged: "These DNS addresses are already saved.",
    searchCustomers: "Search customers",
    connection: "Connection",
    allCustomers: "All customers",
    online: "Online",
    offline: "Offline",
    remaining: "Time remaining",
    traffic: "VPN traffic",
    noMatchingCustomers: "No customers match your search.",
    daysHours: "{days} d {hours} hr",
    hoursMinutes: "{hours} hr {minutes} min",
    minutesOnly: "{minutes} min",
    connectedNow: "{count} customers online",
    telemetryUnavailable: "Live status unavailable",
    liveOnly: "Active sessions only",
    panelUpdate: "Panel update",
    checkingUpdate: "Checking for updates…",
    checkUpdate: "Check version",
    installUpdate: "Install update",
    retryUpdate: "Retry update",
    updateBanner: "↑ v{version} available",
    updateRunning: "Installing the update. The panel may briefly restart.",
    updateFailed: "The update to v{version} did not complete.",
    releaseInfo: "Installed v{current} · Tested stable release v{latest}",
    upToDate: "Panel is up to date · v{version}",
    releaseUnavailable: "Installed v{version} · Could not verify the stable release.",
    updateTimeout: "The update result is still pending. Check again in Settings.",
    diagnostics: "VPN connection diagnostics",
    diagnosticsHint: "Checks server routing, NAT, DNS, and idle mobile VPN recovery. It does not measure phone speeds.",
    runDiagnostics: "Test connection",
    repairNetwork: "Repair VPN traffic",
    testForwarding: "IPv4 forwarding",
    testRoute: "VPN default route",
    testNat: "NAT, UDP forwarding, and TCP packet size",
    testMobileDpd: "Idle mobile connection check",
    testTcpFallback: "TCP fallback if UDP stalls",
    testKeepalive: "Idle connection keepalive",
    disconnectSession: "Disconnect session",
    confirmDisconnectSession: "Disconnect the active VPN sessions for “{user}”?",
    sessionDisconnected: "Customer session disconnected.",
    sessionResetQueued: "Session disconnect queued for the node.",
    noSessionToReset: "No active session found to disconnect.",
    sessionResetUnavailable: "Some servers could not report their sessions.",
    testDns: "VPN DNS resolver",
    testHttps: "VPS HTTPS access",
    testUdp: "VPN UDP listener",
    testOk: "Passed",
    testFail: "Check",
    repairDone: "VPN traffic and mobile reconnect settings applied. Clients may need to reconnect.",
    confirmRepair: "VPN settings will be repaired. Restarting the VPN service may briefly disconnect connected customers. Continue?",
    panelName:'ANYCONNECT PANEL',overview:'Overview',customers:'Customers',settings:'Settings',activity:'Activity',panelVersion:'Panel version',logout:'Sign out',controlCenter:'CONTROL CENTER',language:'Language',lightTheme:'Light theme',darkTheme:'Dark theme',serverStatus:'SERVER STATUS',loading:'Loading',checkingService:'Checking service',customerAccounts:'CUSTOMER ACCOUNTS',activeAndDisabled:'Active and disabled accounts',vpnAddress:'VPN ADDRESS',connectionPort:'Connection port:',domainWarning:'The VPN domain was not found in the certificate settings. Profile URLs may not work; update the installer with the same VPN domain.',authWarning:'VPN user file',authWarningEnd:'was not found. Accounts created in the panel may not connect.',accessManagement:'ACCESS MANAGEMENT',addCustomer:'＋ Add customer',username:'Username',vpnPassword:'VPN password',passwordPlaceholder:'Enter a password or generate one',generatePassword:'Generate secure password',deviceLimit:'Concurrent device limit',deviceLimitShort:'DEVICE LIMIT',device1:'1 device',device2:'2 devices',device3:'3 devices',device4:'4 devices',subscriptionTerm:'Subscription term',byDays:'Number of days',specificDate:'Expiry date',unlimited:'Unlimited',days:'Days',expiryDate:'Expiry date',createCustomer:'Create customer',cancel:'Cancel',status:'STATUS',expiry:'EXPIRY DATE',profile:'ANYCONNECT PROFILE',actions:'ACTIONS',customersLoading:'Loading customers…',serverSettings:'SERVER SETTINGS',dnsNote:'Changing DNS restarts the VPN service',subscriptionAndServers:'Stable subscription and VPN servers',subscriptionNote:'This address is used in shared and personal setup links. The XML lists the selected active VPN server first, then the backup.',subscriptionBase:'Primary subscription URL',subscriptionRequired:'Save the primary subscription URL in Settings before creating a customer.',subscriptionExample:'Example: https://sub.example.com. An HTTPS reverse proxy address such as Fly.io is supported.',primaryVpn:'Primary VPN domain/IP',backupVpn:'Backup VPN domain/IP',hostPlaceholder:'vpn.example.com or IP',backupPlaceholder:'Backup domain or IP',port:'Port',backupPort:'Backup port',activeServer:'Server listed first in profile',primary:'Primary',backup:'Backup',saveServers:'Save subscription and servers',dnsServers:'DNS servers',dnsHelp:'Enter one IPv4 or IPv6 address per line',saveDns:'Save DNS settings',vpnService:'VPN service',serviceCheckNote:'Check the configuration before restarting.',checkConfig:'Check configuration',restartVpn:'Restart VPN',changePanelPassword:'Change panel password',currentPassword:'Current panel password',newPassword:'New password',newPasswordPlaceholder:'Enter the new password',updatePanelPassword:'Update panel password',adminActions:'ADMIN ACTIONS',recentActivity:'Recent activity',refresh:'Refresh',activityLoading:'Loading activity…',vpnLogs:'VPN service logs',chooseExpiry:'How do you want to set the term?',save:'Save',unlimitedDate:'Unlimited',unknown:'Unknown',serviceStartUnknown:'Start time unavailable',notConfigured:'Not configured',noLogs:'No logs yet.',noCustomers:'No customers yet. Add the first account.',noActivity:'No administrator activity yet.',done:'Done',active:'Active',expired:'Expired',disabled:'Disabled',stop:'Disable',extend:'Extend term',enable:'Enable',unavailable:'Unavailable',term:'Term',deviceLimitAction:'Device limit',password:'Password',delete:'Delete',daysPrompt:'Concurrent device limit (1–10):',limitInvalid:'Device limit must be from 1 to 10.',confirmDelete:'Delete account “{user}”?',confirmDisable:'Disable account “{user}”?',confirmRestart:'Restart the VPN service? Connected users will be disconnected.',passwordPrompt:'New VPN password for {user}:',passwordInvalid:'Password cannot be empty and must be 128 characters or fewer.',expiryInvalid:'Term must be from 1 to 3650 days.',dateRequired:'Choose an expiry date.',createdCopied:'Customer added. Login details and profile copied to clipboard.',customerAdded:'Customer added.',limitUpdated:'Concurrent device limit updated.',customerDeleted:'Customer deleted.',enabledToast:'Account enabled.',disabledToast:'Account disabled.',expiryUpdated:'Subscription term updated.',passwordUpdated:'VPN password updated.',dnsSaved:'DNS settings saved.',serversSaved:'Subscription and servers saved.',configValid:'Configuration is valid.',vpnRestarted:'VPN service restarted.',creating:'Creating…',unlimitedTerm:'Unlimited',expiryTitle:'Subscription term: {user}',unnamed:'User',copyCredentials:'Username: {user}\nVPN password: {password}\nConcurrent device limit: {limit}\nPersonal AnyConnect setup link: {url}',eventAdd:'Customer created',eventDelete:'Customer deleted',eventDisable:'Customer disabled',eventEnable:'Customer enabled',eventExpiry:'Subscription term updated',eventPassword:'VPN password reset',eventDns:'DNS settings changed',eventRestart:'VPN service restarted',eventNetwork:'Subscription and VPN endpoints updated'
  }
};

const nodeWords = {
  tr: {
    nodesTitle:'VPN sunucuları', nodeActive:'Aktif VPN sunucusu', nodeStandby:'Yedek VPN sunucusu',
    nodeRouteHint:'Ana paneli veya hazır bir node’u seç ve kaydet. Müşteri aynı kurulum linkindeki Bağlan düğmesiyle seçilen sunucuya bağlanır.',
    nodePublished:'Kurulum linkindeki VPN adresi',
    nodeLocal:'Ayarlardaki VPN sunucusu', nodeNoStandby:'Ayarlardaki yedek', nodeFailover:'Yedeğe geç',
    nodeAdd:'Node ekle', nodeName:'Sunucu adı', nodeHost:'VPN ve sertifika alan adı',
    nodeMakeKey:'Kayıt anahtarı oluştur', nodeCopyKey:'Anahtarı kopyala', nodeCopied:'Node anahtarı kopyalandı.',
    nodeKeyHint:'Yeni VPS’te kurulum betiğini çalıştır. Node’u seç, panel adresini ve bu anahtarı gir. Sertifika için node’da sudo any-node certificate komutunu kullan.',
    nodeEmpty:'Henüz bağlı VPN node yok.', nodeReady:'Hazır', nodePending:'Kayıt bekleniyor', nodeOffline:'Panel bağlantısı kesildi',
    nodeCertificate:'SSL bekleniyor', nodeVpn:'VPN kontrolü gerekli', nodeSyncing:'Hesaplar eşitleniyor',
    nodeLastSeen:'Son iletişim', nodeCertExpiry:'SSL bitişi', nodeRoutingSaved:'VPN sunucusu seçimi güncellendi.',
    nodeConfirmFailover:'Etkin VPN adresi {name} olarak değişsin mi? Müşteriler aynı linkten yeniden bağlanabilir.',
    nodeConfirmRemove:'{name} node’u panelden kaldırılsın mı? Hesap eşitlemesi durur. Son bildirilen müşteri trafiği korunur.',
    nodeRemoved:'Node kaldırıldı.',
  },
  en: {
    nodesTitle:'VPN servers', nodeActive:'Active VPN server', nodeStandby:'Standby VPN server',
    nodeRouteHint:'Select the main panel or a ready node and save. Customers use Connect on the same setup link to reach the selected server.',
    nodePublished:'VPN address in the setup link',
    nodeLocal:'VPN server from Settings', nodeNoStandby:'Standby from Settings', nodeFailover:'Switch to standby',
    nodeAdd:'Add node', nodeName:'Server name', nodeHost:'VPN and certificate hostname',
    nodeMakeKey:'Create enrollment key', nodeCopyKey:'Copy key', nodeCopied:'Node key copied.',
    nodeKeyHint:'Run the installer on the new VPS. Select Node and enter the panel address and this key. Run sudo any-node certificate on the node to set up TLS.',
    nodeEmpty:'No managed VPN nodes yet.', nodeReady:'Ready', nodePending:'Awaiting enrollment', nodeOffline:'Disconnected from panel',
    nodeCertificate:'Awaiting SSL', nodeVpn:'Check VPN service', nodeSyncing:'Synchronizing accounts',
    nodeLastSeen:'Last contact', nodeCertExpiry:'Certificate expiry', nodeRoutingSaved:'VPN server selection updated.',
    nodeConfirmFailover:'Switch the active VPN server to {name}? Customers can reconnect using the same link.',
    nodeConfirmRemove:'Remove {name} from the panel? Account sync stops. The last reported customer traffic totals are kept.',
    nodeRemoved:'Node removed.',
  },
  ru: {
    nodesTitle:'Серверы VPN', nodeActive:'Активный VPN-сервер', nodeStandby:'Резервный VPN-сервер',
    nodeRouteHint:'Выберите основную панель или готовый узел и сохраните. Клиенты подключаются к выбранному серверу по прежней ссылке настройки.',
    nodePublished:'Адрес VPN по ссылке настройки',
    nodeLocal:'Сервер VPN из настроек', nodeNoStandby:'Резервный из настроек', nodeFailover:'Перейти на резервный',
    nodeAdd:'Добавить узел', nodeName:'Имя сервера', nodeHost:'Домен VPN и сертификата',
    nodeMakeKey:'Создать ключ регистрации', nodeCopyKey:'Копировать ключ', nodeCopied:'Ключ узла скопирован.',
    nodeKeyHint:'Запустите установщик на новом VPS. Выберите узел и введите адрес панели и этот ключ. Для настройки TLS выполните sudo any-node certificate на узле.',
    nodeEmpty:'Управляемых узлов VPN пока нет.', nodeReady:'Готов', nodePending:'Ожидает регистрации', nodeOffline:'Нет связи с панелью',
    nodeCertificate:'Ожидает SSL', nodeVpn:'Проверьте службу VPN', nodeSyncing:'Синхронизация аккаунтов',
    nodeLastSeen:'Последняя связь', nodeCertExpiry:'Срок действия сертификата', nodeRoutingSaved:'Выбор серверов VPN обновлён.',
    nodeConfirmFailover:'Сделать {name} активным сервером VPN? Клиенты могут подключиться по прежней ссылке.',
    nodeConfirmRemove:'Удалить {name} из панели? Синхронизация аккаунтов прекратится. Последние данные о трафике клиентов сохранятся.',
    nodeRemoved:'Узел удалён.',
  },
};
const dashboardWords = {
  tr: { panelMenu:'Menü', copySharedSetup:'Ortak kurulum linkini kopyala', nodeReveal:'Kayıt anahtarı',
    nodeRecover:'Yeni kayıt anahtarı oluştur', nodeKeyWaiting:'Anahtar, node yeniden iletişim kurunca görünecek.',
    nodeSaved:'Node kaydedildi. Kayıt anahtarı göz düğmesinde.', testServer:'Test edilecek VPN sunucusu',
    testLocal:'Ana panel sunucusu', testEndpointDns:'Alan adı çözümleme', testEndpointTcp:'VPN TCP erişimi',
    testEndpointTls:'TLS sertifikası doğrulama', testExternal:'Node’un son raporu yerel kontrolleri gösterir. Eşleşme yalnızca ocserv ve ocserv-worker dosyalarını kapsar. UFW kuralı, dışarıdan UDP erişimini doğrulamaz.',
    nodeMetricsWait:'Ölçüm bekleniyor. Bu VPS’te güncel node kurulumunu çalıştır.',
    nodeVersion:"Node ajanı",
    nodeUpdate:"Ajanı güncelle",
    nodeUpdateAvailable:"v{version} yüklenebilir",
    nodeUpdateCurrent:"Güncel",
    nodeUpdateConfirm:"“{name}” node’unda yönetim ajanı v{version} sürümüne güncellensin mi? VPN motoru korunur.",
    nodeUpdateQueued:"Güncelleme sırada",
    nodeUpdateRunning:"Güncelleniyor",
    nodeUpdateVerifying:"VPN ve hesap eşitlemesi doğrulanıyor",
    nodeUpdateInstalled:"Güncelleme tamamlandı",
    nodeUpdateFailed:"Güncelleme başarısız",
    nodeUpdateExpired:"Node’dan güncelleme yanıtı alınamadı",
    nodeUpdateBootstrap:"Panelden güncellemeyi açmak için bu node’da güncel kurulum betiğini bir kez çalıştır.",
    nodeUpdateNoRelease:"Sürüm bilgisi alınamadı",
    tunnelTitle:"VPN tüneli",
    tunnelDomain:"Giriş VPN domaini",
    tunnelEnroll:"Giriş VPS’ini kaydet",
    tunnelExit:"VPN çıkış sunucusu",
    tunnelIP:"Çıkış WireGuard IPv4",
    tunnelApply:"Çıkışı uygula",
    tunnelLocal:"Ana panel sunucusu",
    tunnelDirect:"Tünel kapalı · Doğrudan bağlantı",
    tunnelWaiting:"Giriş VPS’inin bağlantısı bekleniyor",
    tunnelConfigure:"İstemcilerin bağlanacağı domaini kaydet. Ardından giriş VPS’inde kurulumu --gateway ile çalıştır.",
    tunnelActive:"Aktif çıkış · {name}",
    tunnelTesting:"Yeni çıkış kontrol ediliyor",
    tunnelTls:"Seçilen çıkışın sertifikası giriş domainini doğrulayamadı.",
    tunnelCertificateHint:"Komutu çıkış VPS’inde çalıştır ({name}). Kurulum sertifikayı alıp VPN’e uygular.",
    tunnelCertificateCopy:"TLS kurulum komutunu kopyala",
    tunnelInstallerCopied:"Kurulum komutu kopyalandı.",
    tunnelPublic:"Giriş domainine dışarıdan TLS erişimi doğrulanamadı. DNS ve giriş VPS güvenlik duvarını kontrol et.",
    tunnelRoute:"Giriş VPS’i seçilen çıkışa WireGuard üzerinden ulaşamadı.",
    tunnelFirewall:"Giriş VPS’i yönlendirme kurallarını uygulayamadı.",
    tunnelConfirm:"VPN çıkışı {name} olarak değişsin mi? Açık oturumların yeniden bağlanması gerekebilir.",
    tunnelKeyHint:"Giriş VPS’i --gateway kurulumunda bu anahtarı isteyecek.",
    tunnelCopied:"Giriş anahtarı kopyalandı.",
    tunnelCurrentExit:"Kullanılan çıkış",
    tunnelDirectNow:"Doğrudan bağlantı",
    tunnelReady:"Çıkış seçebilirsin",
    tunnelNotConfigured:"Giriş domainini kaydet",
    tunnelSaving:"Kaydediliyor…",
    tunnelSaved:"Çıkış isteği kaydedildi.",
    tunnelRegistered:"Giriş domaini kaydedildi.",
    tunnelGateway:"Giriş VPS’i",
    tunnelSetupMode:"Kurulum",
    tunnelAutomatic:"Ana panele otomatik tünel",
    tunnelManual:"Elle WireGuard yapılandırması",
    tunnelHubHint:"Önce ana panel VPS’inde tünel çıkışını bir kez kur. Ardından Yenile’ye bas.",
    tunnelHubCopy:"Ana panel kurulum komutunu kopyala",
    tunnelPublicIp:"Giriş VPS’inin genel IPv4 adresi",
    tunnelGatewayCopy:"Giriş kurulum komutunu kopyala",
    tunnelCertificatePending:"TLS sertifikası hazırlanıyor",
    tunnelHubCertificateError:"Sertifika alınamadı. Giriş VPS’inde 80/TCP ve alan adının A kaydını kontrol et.",
    tunnelHubCertificateInstallError:"Sertifika alındı ancak ana VPN servisine yüklenemedi. Ana panelde userrtm-tunnel-hub hizmetinin günlüğünü kontrol et.",
    tunnelAdd:"Yeni tünel ekle",
    tunnelRemovalLabel:"Siliniyor",
    tunnelForceRemove:"Panel kaydını kaldır",
    tunnelForceConfirm:"Kayıt ve anahtar hemen iptal edilir. Giriş VPS’i panele yeniden ulaşınca eski yönlendirmeyi kapatır. O zamana kadar bu VPS eski trafiği iletebilir.",
    tunnelQueued:"Kayıt alındı · Giriş VPS’i bekleniyor",
    tunnelGatewayCheck:"WireGuard ve çıkış kontrol ediliyor",
    tunnelPublicCheck:"Giriş domaini dışarıdan doğrulanıyor",
    tunnelDone:"Tünel etkinleştirildi",
    tunnelDoneDetails:"Kurulum linkini yeniden aç. Yeni bağlantı giriş domainini kullanır.",
    tunnelSelectDetails:"Giriş domainini yayımlamak için Aktif VPN sunucusu listesinden VPN tünelini seç ve kaydet.",
    tunnelOffDone:"Tünel kapatıldı",
    tunnelFailed:"Çıkış doğrulanamadı",
    tunnelUnconfirmed:"Doğrulama yanıtı gecikti",
    tunnelUnconfirmedDetails:"Tünel sonucu alınamadı. Giriş VPS’inin bağlantısını kontrol edip yeniden dene.",
    tunnelStepSaved:"Kayıt",
    tunnelStepGateway:"WireGuard ve çıkış",
    tunnelStepPublic:"Dış erişim ve TLS",
    tunnelRetry:"Yeniden dene",
    tunnelPeer:"Bu IP için WireGuard eşi eksik. Çıkış sunucusunun açık anahtarını aşağıya girip yeniden dene.",
    tunnelExitKey:"Çıkışın WireGuard açık anahtarı",
    tunnelExitKeyHint:"Anahtarı çıkış sunucusunda sudo wg show userrtm public-key komutuyla al. Eş daha önce eklendiyse boş bırak.",
    tunnelExitKeyUpdate:"Panelden eş eklemek için önce giriş VPS’ini güncelle.",
    tunnelPeerConfig:"WireGuard eşi kaydedilemedi. Anahtar ile IP eşleşmesini kontrol et.",
    tunnelRemoveTitle:"VPN tünelini sil",
    tunnelRemoveConfirm:"Giriş domaini kaydı kaldırılacak ve kayıt anahtarı iptal edilecek. Tünel üzerinden bağlı müşterilerin yeniden bağlanması gerekebilir.",
    tunnelRemoving:"Siliniyor · Giriş VPS’i bekleniyor",
    tunnelRemoved:"Tünel kaydı silindi.",
    tunnelRemoveFailed:"Tünel kaydı silinemedi",
    tunnelRemoveWait:"Giriş VPS’inden silme onayı bekleniyor.",
    tunnelHandshake:"WireGuard el sıkışması görülmedi. Giriş VPS’inde 51820/UDP erişimini ve eş anahtarlarını kontrol et.",
    tunnelDns:"Giriş domaini için herkese açık IPv4 adresi bulunamadı. DNS A kaydını kontrol et.",
    tunnelPublicTcp:"Giriş domainine 443/TCP üzerinden ulaşılamadı. DNS adresini ve giriş VPS güvenlik duvarını kontrol et.",
    tunnelPublicTls:"Giriş VPS’ine ulaşıldı ancak domainin TLS sertifikası doğrulanamadı.",
    tunnelRouteDetails:"WireGuard çıkış IP’sinde VPN portuna ulaşılamadı. Çıkış sunucusundaki ocserv dinleyicisini ve güvenlik duvarını kontrol et.",
    nodeTest:'Teşhis', nodeRam:'RAM', nodeCpu:'CPU', nodeTraffic:'VPN trafiği', nodeSessions:'Açık oturumlar' },
  en: { panelMenu:'Menu', copySharedSetup:'Copy shared setup link', nodeReveal:'Enrollment key',
    nodeRecover:'Create replacement enrollment key', nodeKeyWaiting:'The key will appear after the node contacts the panel.',
    nodeSaved:'Node saved. Use the eye button for its key.', testServer:'VPN server to test',
    testLocal:'Main panel server', testEndpointDns:'DNS resolution', testEndpointTcp:'VPN TCP reachability',
    testEndpointTls:'TLS certificate validation', testExternal:'Local checks come from the latest node report. A match covers only the ocserv and ocserv-worker files. A UFW rule cannot confirm external UDP access.',
    nodeMetricsWait:'Waiting for metrics. Run the current node installer on this VPS.',
    nodeVersion:"Node agent",
    nodeUpdate:"Update agent",
    nodeUpdateAvailable:"v{version} is available",
    nodeUpdateCurrent:"Up to date",
    nodeUpdateConfirm:"Update the management agent on “{name}” to v{version}? The VPN engine stays unchanged.",
    nodeUpdateQueued:"Update queued",
    nodeUpdateRunning:"Updating",
    nodeUpdateVerifying:"Checking VPN health and account sync",
    nodeUpdateInstalled:"Update installed",
    nodeUpdateFailed:"Update failed",
    nodeUpdateExpired:"No update confirmation from the node",
    nodeUpdateBootstrap:"Run the current installer once on this node to enable dashboard updates.",
    nodeUpdateNoRelease:"Release information unavailable",
    tunnelTitle:"VPN tunnel",
    tunnelDomain:"Public VPN gateway domain",
    tunnelEnroll:"Register gateway VPS",
    tunnelExit:"VPN exit server",
    tunnelIP:"Exit WireGuard IPv4",
    tunnelApply:"Apply exit",
    tunnelLocal:"Main panel server",
    tunnelDirect:"Tunnel off · Direct VPN",
    tunnelWaiting:"Waiting for the gateway VPS",
    tunnelConfigure:"Register the client VPN domain, then run the installer with --gateway on the entrance VPS.",
    tunnelActive:"Active exit · {name}",
    tunnelTesting:"Checking the requested exit",
    tunnelTls:"The exit could not present a valid certificate for the gateway domain.",
    tunnelCertificateHint:"Run the command on the exit VPS ({name}) to obtain and install its VPN certificate.",
    tunnelCertificateCopy:"Copy TLS setup command",
    tunnelInstallerCopied:"Setup command copied.",
    tunnelPublic:"Public TLS access to the gateway domain could not be verified. Check DNS and the gateway firewall.",
    tunnelRoute:"The gateway could not reach the exit over WireGuard.",
    tunnelFirewall:"The gateway could not apply the forwarding rules.",
    tunnelConfirm:"Switch the VPN exit to {name}? Existing sessions may need to reconnect.",
    tunnelKeyHint:"The gateway VPS requests this key during --gateway setup.",
    tunnelCopied:"Gateway key copied.",
    tunnelCurrentExit:"Current exit",
    tunnelDirectNow:"Direct connection",
    tunnelReady:"Ready to select an exit",
    tunnelNotConfigured:"Register the gateway domain",
    tunnelSaving:"Saving…",
    tunnelSaved:"Exit request saved.",
    tunnelRegistered:"Gateway domain saved.",
    tunnelGateway:"Gateway VPS",
    tunnelSetupMode:"Setup",
    tunnelAutomatic:"Automatic tunnel to the main panel",
    tunnelManual:"Manual WireGuard setup",
    tunnelHubHint:"Prepare the tunnel exit once on the main panel VPS, then refresh.",
    tunnelHubCopy:"Copy main panel setup command",
    tunnelPublicIp:"Gateway public IPv4 address",
    tunnelGatewayCopy:"Copy gateway setup command",
    tunnelCertificatePending:"Preparing the TLS certificate",
    tunnelHubCertificateError:"Could not issue the certificate. Check the gateway TCP port 80 and DNS A record.",
    tunnelHubCertificateInstallError:"The certificate was issued but could not be loaded by the main VPN service. Check the userrtm-tunnel-hub service log on the main server.",
    tunnelAdd:"Add a tunnel",
    tunnelRemovalLabel:"Removing",
    tunnelForceRemove:"Remove panel registration",
    tunnelForceConfirm:"The registration and key are revoked immediately. Forwarding may continue until the gateway can reach the panel and receive the revocation.",
    tunnelQueued:"Saved · Waiting for gateway",
    tunnelGatewayCheck:"Checking WireGuard and the exit server",
    tunnelPublicCheck:"Verifying public gateway access",
    tunnelDone:"Tunnel activated",
    tunnelDoneDetails:"Reopen the setup link. New VPN connections use the gateway domain.",
    tunnelSelectDetails:"To publish the gateway domain, select VPN tunnel under Active VPN server and save.",
    tunnelOffDone:"Tunnel disabled",
    tunnelFailed:"Exit could not be verified",
    tunnelUnconfirmed:"Verification response delayed",
    tunnelUnconfirmedDetails:"The gateway has not returned a result. Check its connection and retry.",
    tunnelStepSaved:"Request",
    tunnelStepGateway:"WireGuard and exit",
    tunnelStepPublic:"Public access and TLS",
    tunnelRetry:"Retry",
    tunnelPeer:"This IP has no WireGuard peer. Enter the exit server’s public key below and retry.",
    tunnelExitKey:"Exit WireGuard public key",
    tunnelExitKeyHint:"On the exit server, run sudo wg show userrtm public-key. Leave blank if the peer is already configured.",
    tunnelExitKeyUpdate:"Update the gateway VPS to add the peer from the panel.",
    tunnelPeerConfig:"Could not save the WireGuard peer. Check the key and IP assignment.",
    tunnelRemoveTitle:"Remove VPN tunnel",
    tunnelRemoveConfirm:"This removes the gateway domain and revokes its enrollment key. Clients connected through the tunnel may need to reconnect.",
    tunnelRemoving:"Removing · Waiting for gateway",
    tunnelRemoved:"Tunnel registration removed.",
    tunnelRemoveFailed:"Could not remove the tunnel registration",
    tunnelRemoveWait:"The gateway has yet to confirm removal.",
    tunnelHandshake:"No recent WireGuard handshake. Check 51820/UDP reachability and peer keys.",
    tunnelDns:"No public IPv4 address was found for the gateway. Check its DNS A record.",
    tunnelPublicTcp:"The gateway is unreachable on 443/TCP. Check its DNS address and firewall.",
    tunnelPublicTls:"The gateway was reached, but its TLS certificate could not be verified for this domain.",
    tunnelRouteDetails:"The VPN port is unreachable at the WireGuard exit IP. Check the ocserv listener and exit firewall.",
    nodeTest:'Diagnostics', nodeRam:'RAM', nodeCpu:'CPU', nodeTraffic:'VPN traffic', nodeSessions:'Open sessions' },
  ru: { panelMenu:'Меню', copySharedSetup:'Скопировать общую ссылку', nodeReveal:'Ключ регистрации',
    nodeRecover:'Создать новый ключ регистрации', nodeKeyWaiting:'Ключ появится после подключения узла к панели.',
    nodeSaved:'Узел сохранён. Нажмите значок глаза, чтобы увидеть ключ.', testServer:'Сервер VPN для проверки',
    testLocal:'Сервер основной панели', testEndpointDns:'Разрешение домена', testEndpointTcp:'Доступность VPN по TCP',
    testEndpointTls:'Проверка сертификата TLS', testExternal:'Локальные проверки взяты из последнего отчёта узла. Сравниваются только файлы ocserv и ocserv-worker. Правило UFW не подтверждает доступ по UDP извне.',
    nodeMetricsWait:'Ожидание данных. Запустите актуальный установщик узла на этом VPS.',
    nodeVersion:"Агент узла",
    nodeUpdate:"Обновить агент",
    nodeUpdateAvailable:"Доступна версия {version}",
    nodeUpdateCurrent:"Актуальная версия",
    nodeUpdateConfirm:"Обновить агент управления узла «{name}» до v{version}? Версия VPN-сервера сохранится.",
    nodeUpdateQueued:"Обновление в очереди",
    nodeUpdateRunning:"Идёт обновление",
    nodeUpdateVerifying:"Проверка VPN и синхронизации аккаунтов",
    nodeUpdateInstalled:"Обновление установлено",
    nodeUpdateFailed:"Не удалось обновить",
    nodeUpdateExpired:"Узел не подтвердил обновление",
    nodeUpdateBootstrap:"Один раз запустите актуальный установщик на этом узле, чтобы включить обновления из панели.",
    nodeUpdateNoRelease:"Сведения о версии недоступны",
    tunnelTitle:"Туннель VPN",
    tunnelDomain:"Домен VPN-шлюза",
    tunnelEnroll:"Зарегистрировать шлюз",
    tunnelExit:"Выходной сервер VPN",
    tunnelIP:"IPv4 WireGuard выхода",
    tunnelApply:"Применить выход",
    tunnelLocal:"Основной сервер панели",
    tunnelDirect:"Туннель выключен · Прямое соединение",
    tunnelWaiting:"Ожидание подключения шлюза",
    tunnelConfigure:"Укажите домен для клиентов, затем запустите установщик с --gateway на сервере шлюза.",
    tunnelActive:"Активный выход · {name}",
    tunnelTesting:"Проверяем новый выход",
    tunnelTls:"Сертификат выходного сервера не прошёл проверку для домена шлюза.",
    tunnelCertificateHint:"Выполните команду на выходном VPS ({name}), чтобы получить и установить сертификат VPN.",
    tunnelCertificateCopy:"Скопировать команду настройки TLS",
    tunnelInstallerCopied:"Команда установки скопирована.",
    tunnelPublic:"Не удалось подтвердить внешний доступ TLS к шлюзу. Проверьте DNS и брандмауэр.",
    tunnelRoute:"Шлюз не смог связаться с выходом по WireGuard.",
    tunnelFirewall:"Шлюз не смог применить правила перенаправления.",
    tunnelConfirm:"Изменить выход VPN на {name}? Активным сеансам может потребоваться переподключение.",
    tunnelKeyHint:"Шлюз запросит этот ключ при установке с --gateway.",
    tunnelCopied:"Ключ шлюза скопирован.",
    tunnelCurrentExit:"Текущий выход",
    tunnelDirectNow:"Прямое соединение",
    tunnelReady:"Можно выбрать выход",
    tunnelNotConfigured:"Зарегистрируйте домен шлюза",
    tunnelSaving:"Сохранение…",
    tunnelSaved:"Запрос на смену выхода сохранён.",
    tunnelRegistered:"Домен шлюза сохранён.",
    tunnelGateway:"Входной VPS",
    tunnelSetupMode:"Установка",
    tunnelAutomatic:"Автоматический туннель к основной панели",
    tunnelManual:"Ручная настройка WireGuard",
    tunnelHubHint:"Один раз подготовьте выход на VPS панели, затем обновите данные.",
    tunnelHubCopy:"Скопировать команду для панели",
    tunnelPublicIp:"Публичный IPv4 шлюза",
    tunnelGatewayCopy:"Скопировать команду для шлюза",
    tunnelCertificatePending:"Подготавливается сертификат TLS",
    tunnelHubCertificateError:"Не удалось получить сертификат. Проверьте TCP-порт 80 шлюза и запись DNS A.",
    tunnelHubCertificateInstallError:"Сертификат выпущен, но основной VPN-сервис не смог его загрузить. Проверьте журнал userrtm-tunnel-hub на основном сервере.",
    tunnelAdd:"Добавить туннель",
    tunnelRemovalLabel:"Удаляется",
    tunnelForceRemove:"Удалить регистрацию в панели",
    tunnelForceConfirm:"Регистрация и ключ сразу отзываются. Перенаправление может продолжаться до восстановления связи шлюза с панелью.",
    tunnelQueued:"Сохранено · Ожидание шлюза",
    tunnelGatewayCheck:"Проверяем WireGuard и выходной сервер",
    tunnelPublicCheck:"Проверяем внешний доступ к шлюзу",
    tunnelDone:"Туннель активирован",
    tunnelDoneDetails:"Снова откройте ссылку настройки. Новые подключения используют домен шлюза.",
    tunnelSelectDetails:"Чтобы использовать домен шлюза, выберите VPN-туннель в списке активных серверов и сохраните.",
    tunnelOffDone:"Туннель выключен",
    tunnelFailed:"Не удалось проверить выход",
    tunnelUnconfirmed:"Ответ проверки задерживается",
    tunnelUnconfirmedDetails:"Результат не получен. Проверьте подключение шлюза и повторите попытку.",
    tunnelStepSaved:"Запрос",
    tunnelStepGateway:"WireGuard и выход",
    tunnelStepPublic:"Внешний доступ и TLS",
    tunnelRetry:"Повторить",
    tunnelPeer:"Для этого IP нет пира WireGuard. Введите открытый ключ выходного сервера ниже и повторите попытку.",
    tunnelExitKey:"Открытый ключ WireGuard выхода",
    tunnelExitKeyHint:"На выходном сервере выполните sudo wg show userrtm public-key. Если пир уже настроен, оставьте поле пустым.",
    tunnelExitKeyUpdate:"Обновите сервер шлюза, чтобы добавить пир из панели.",
    tunnelPeerConfig:"Не удалось сохранить пир WireGuard. Проверьте соответствие ключа и IP.",
    tunnelRemoveTitle:"Удалить VPN-туннель",
    tunnelRemoveConfirm:"Домен шлюза будет удалён, а ключ регистрации отозван. Клиентам туннеля может потребоваться переподключение.",
    tunnelRemoving:"Удаляем · Ожидаем шлюз",
    tunnelRemoved:"Регистрация туннеля удалена.",
    tunnelRemoveFailed:"Не удалось удалить регистрацию туннеля",
    tunnelRemoveWait:"Ожидаем подтверждения удаления от шлюза.",
    tunnelHandshake:"Нет недавнего рукопожатия WireGuard. Проверьте доступность 51820/UDP и ключи пиров.",
    tunnelDns:"Для шлюза не найден публичный IPv4. Проверьте запись DNS A.",
    tunnelPublicTcp:"Шлюз недоступен по 443/TCP. Проверьте адрес DNS и брандмауэр.",
    tunnelPublicTls:"Шлюз доступен, но сертификат TLS не подтверждён для этого домена.",
    tunnelRouteDetails:"Порт VPN недоступен по адресу выхода WireGuard. Проверьте ocserv и брандмауэр.",
    nodeTest:'Диагностика', nodeRam:'ОЗУ', nodeCpu:'ЦП', nodeTraffic:'Трафик VPN', nodeSessions:'Открытые сессии' },
};
for (const [code, entries] of Object.entries(nodeWords)) Object.assign(words[code], entries, dashboardWords[code]);
words.tk = {
  liveSpeed: "Häzirki VPN tizligi",
  speedDownload: "Göçürip almak",
  speedUpload: "Ýüklemek",
  speedSampling: "Ölçelýär…",
  speedUnavailable: "Hasaplaýjylar elýeterli däl",
  speedWindow: "Soňky {seconds} sekuntdaky ortaça tizlik",
  lastReportedModel: "Soňky habar berlen model – {model}",
  cpuMetricHint: "{count} logiki prosessor",
  cpuUsage: "CPU ulanylyşy",
  cpuAverage: "{seconds} sekuntdaky ortaça görkeziji",
  activeUsers: "Işjeň ulanyjylar",
  activeMetricHint: "Möhleti dolmadyk açyk hasaplar",
  onlineNow: "Häzir onlaýn",
  totalKeys: "Açarlaryň umumy sany",
  totalLiveSpeed: "Umumy VPN tizligi",
  partialSpeed: "Doly däl ölçeg",
  refreshCustomers: "Müşderileriň sanawyny täzele",
  customersRefreshed: "Müşderileriň sanawy täzelendi.",
  moreActions: "Başga amallar",
  dataUsage: "Maglumat sarp edilişi",
  memoryUsage: "RAM ulanylyşy",
  sessionsCount: "{count} işjeň sessiýa",
  liveTrafficMetric: "Işjeň sessiýalar – {traffic}",
  memoryMetricHint: "Jemi {total} · {percent}% ulanyldy",
  customerList: "Müşderileriň sanawy",
  sharedProfile: "Umumy gurnama salgysy",
  sharedProfileNote: "Müşderiler şu sahypadan profil goşýarlar we öz VPN hasaplaryna girýärler.",
  copySharedProfile: "Salgyny göçür",
  sharedProfileCopied: "Umumy gurnama salgysy göçürildi.",
  personalSetup: "Şahsy salgyny göçür",
  personalSetupCopied: "Şahsy gurnama salgysy göçürildi.",
  setupPasswordMissing: "Şahsy salgyda parol ýok. Parol bölüminde häzirki paroly täzeden ýatda saklaň ýa-da täze parol belläň. Soňra täze salgyny göçüriň.",
  passwordSetupUpdated: "VPN paroly täzelendi. Täze şahsy gurnama salgysyny göçüriň.",
  clipboardUnavailable: "Brauzer maglumatlary alyş-çalyş buferine göçürip bilmedi.",
  deleteAccount: "Hasaby poz",
  disableAccount: "Hasaby duruz",
  editVpnPassword: "VPN parolyny üýtget",
  credentialsTitle: "Müşderiniň giriş maglumatlary",
  closeModal: "Ýap",
  accountState: "Hasabyň ýagdaýy",
  lastConnect: "Soňky birikme",
  lastDisconnect: "Soňky üzülme",
  noSessionRecord: "Sessiýa ýazgysy ýok",
  reportedDevices: "Habar berlen enjamlar",
  modelNotReported: "Model habar berilmedi",
  deviceModelFromSetup: "Gurnama sahypasynda anyklandy",
  sessionLimitLabel: "{count} / {limit} işjeň sessiýa",
  installedVersion: "Gurnalan wersiýa v{version}",
  stageQueued: "Täzelenme başlaýar…",
  stageChecking: "Täze wersiýa barlanýar",
  stageDownloading: "Paket göçürilip alynýar",
  stageValidating: "Paket barlanýar",
  stageInstalling: "Faýllar gurnalýar",
  stageRestarting: "Panel gaýtadan işe girizilýär",
  stageHealth: "Paneliň elýeterliligi barlanýar",
  stageRollback: "Öňki wersiýa dikeldilýär…",
  updateStep: "{step}/{total} ädim · {label}",
  updateInstalled: "Täzelenme tamamlandy · v{version}",
  updateFailedGeneric: "Täzelenme tamamlanmady.",
  updateInterrupted: "Täzelenme kesildi. Ýagdaýyny barlaň.",
  updateReconnecting: "Panele gaýtadan birikilýär…",
  defaultDns: "Adaty VPN DNS sazlamalaryny ulan",
  defaultDnsHelp: "VPS 1.1.1.1 we 8.8.8.8 salgylaryny barlaýar. Diňe jogap berýän DNS serwerleri ýatda saklanýar.",
  checkedAt: "Soňky barlag – {time}",
  dnsNoResponse: "Jogap ýok",
  repairDns: "VPN DNS-i düzet",
  dnsRepairHint: "Iň azyndan bir VPN DNS serweri jogap bermedi. Düzedişden soň diňe işleýän serwerler ýatda saklanar. VPN-e gaýtadan birigiň.",
  repairWhatsAppDns: "WhatsApp media DNS-i düzet",
  whatsappDns: "WhatsApp media DNS",
  whatsappTls: "WhatsApp media TLS · VPS",
  dnsRepaired: "Işleýän DNS serwerleri ýatda saklandy – {servers}. VPN-e gaýtadan birigiň.",
  dnsAlreadyWorks: "Sazlanan DNS serwerleri jogap berýär – {servers}.",
  dnsUnchanged: "Bu DNS salgylary eýýäm ýatda saklandy.",
  searchCustomers: "Müşderi gözle",
  connection: "Birikme",
  allCustomers: "Ähli müşderiler",
  online: "Onlaýn",
  offline: "Oflayn",
  remaining: "Galan wagt",
  traffic: "VPN traffigi",
  noMatchingCustomers: "Gözlegiňize laýyk müşderi tapylmady.",
  daysHours: "{days} gün {hours} sag",
  hoursMinutes: "{hours} sag {minutes} min",
  minutesOnly: "{minutes} min",
  connectedNow: "{count} müşderi onlaýn",
  telemetryUnavailable: "Häzirki ýagdaý elýeterli däl",
  liveOnly: "Diňe işjeň sessiýalar",
  panelUpdate: "Paneli täzelemek",
  checkingUpdate: "Täzelenmeler barlanýar…",
  checkUpdate: "Wersiýany barla",
  installUpdate: "Täzelenmäni gurna",
  retryUpdate: "Täzelenmäni gaýtadan synap gör",
  updateBanner: "↑ v{version} elýeterli",
  updateRunning: "Täzelenme gurnalýar. Panel gysga wagtlyk gaýtadan işe girizilip biler.",
  updateFailed: "v{version} wersiýasyna täzelenme tamamlanmady.",
  releaseInfo: "Gurnalan v{current} · Synagdan geçen durnukly wersiýa v{latest}",
  upToDate: "Panel täzelendi · v{version}",
  releaseUnavailable: "Gurnalan v{version} · Durnukly wersiýany barlap bolmady.",
  updateTimeout: "Täzelenmäniň netijesine garaşylýar. Sazlamalarda gaýtadan barlaň.",
  diagnostics: "VPN birikmesini barlamak",
  diagnosticsHint: "Serweriň ugrukdyrylyşyny, NAT, DNS we boş duran mobil birikmäniň dikeldilişini barlaýar. Telefonyň tizligini ölçemeýär.",
  runDiagnostics: "Birikmäni barla",
  repairNetwork: "VPN traffigini düzet",
  testForwarding: "IPv4 ugrukdyrma",
  testRoute: "VPN-iň esasy ugry",
  testNat: "NAT, UDP ugrukdyrma we TCP paketiniň ölçegi",
  testMobileDpd: "Boş duran mobil birikmäni barlamak",
  testTcpFallback: "UDP duranda TCP-e geçmek",
  testKeepalive: "Boş duran birikmäni saklamak",
  disconnectSession: "Sessiýany kes",
  confirmDisconnectSession: "«{user}» ulanyjysynyň işjeň VPN sessiýalary kesilsinmi?",
  sessionDisconnected: "Müşderiniň sessiýasy kesildi.",
  sessionResetQueued: "Sessiýany kesmek haýyşy node nobatyna goşuldy.",
  noSessionToReset: "Kesmek üçin işjeň sessiýa tapylmady.",
  sessionResetUnavailable: "Käbir serwerler sessiýalary barada habar berip bilmedi.",
  testDns: "VPN DNS serweri",
  testHttps: "VPS-den HTTPS elýeterliligi",
  testUdp: "VPN UDP diňleýjisi",
  testOk: "Geçdi",
  testFail: "Barla",
  repairDone: "VPN traffigi we mobil enjamyň täzeden birikme sazlamalary ulanyldy. Müşderilere gaýtadan birikmek gerek bolup biler.",
  confirmRepair: "VPN sazlamalary düzediler. VPN hyzmaty gaýtadan işe girizilende müşderileriň birikmesi gysga wagtlyk kesilip biler. Dowam etmelimi?",
  panelName: "ANYCONNECT PANELI",
  overview: "Umumy syn",
  customers: "Müşderiler",
  settings: "Sazlamalar",
  activity: "Hereketler",
  panelVersion: "Paneliň wersiýasy",
  logout: "Çyk",
  controlCenter: "DOLANDYRYŞ MERKEZI",
  language: "Dil",
  lightTheme: "Açyk tema",
  darkTheme: "Garaňky tema",
  serverStatus: "SERWERIŇ ÝAGDAÝY",
  loading: "Ýüklenýär",
  checkingService: "Hyzmat barlanýar",
  customerAccounts: "MÜŞDERI HASAPLARY",
  activeAndDisabled: "Işjeň we duruzylan hasaplar",
  vpnAddress: "VPN SALGYSY",
  connectionPort: "Birikme porty",
  domainWarning: "Sertifikat sazlamalarynda VPN domeni tapylmady. Profil salgylary işlemän biler. Gurnama skriptini şol VPN domeni bilen täzeläň.",
  authWarning: "VPN ulanyjy faýly",
  authWarningEnd: "tapylmady. Panelde döredilen hasaplar birigip bilmezligi mümkin.",
  accessManagement: "GIRIŞI DOLANDYRMAK",
  addCustomer: "＋ Müşderi goş",
  username: "Ulanyjy ady",
  vpnPassword: "VPN paroly",
  passwordPlaceholder: "Paroly giriziň ýa-da dörediň",
  generatePassword: "Ygtybarly parol döret",
  deviceLimit: "Bir wagtda birigip bilýän enjamlaryň sany",
  deviceLimitShort: "ENJAM ÇÄGI",
  device1: "1 enjam",
  device2: "2 enjam",
  device3: "3 enjam",
  device4: "4 enjam",
  subscriptionTerm: "Abunalyk möhleti",
  byDays: "Gün sany",
  specificDate: "Gutarýan senesi",
  unlimited: "Çäksiz",
  days: "Gün",
  expiryDate: "Gutarýan senesi",
  createCustomer: "Müşderi döret",
  cancel: "Ýatyr",
  status: "ÝAGDAÝ",
  expiry: "GUTARÝAN SENESI",
  profile: "ANYCONNECT PROFILI",
  actions: "AMALLAR",
  customersLoading: "Müşderiler ýüklenýär…",
  serverSettings: "SERWER SAZLAMALARY",
  subscriptionAndServers: "Hemişelik abunalyk we VPN serwerleri",
  subscriptionNote: "Bu salgy umumy we şahsy gurnama salgylarynda ulanylýar. XML-de ilki saýlanan işjeň VPN serweri, soňra ätiýaçlyk serwer görkezilýär.",
  subscriptionBase: "Esasy abunalyk salgysy",
  subscriptionRequired: "Müşderi döretmezden öň Sazlamalarda esasy abunalyk salgysyny ýatda saklaň.",
  subscriptionExample: "Mysal üçin https://sub.example.com. Fly.io ýaly HTTPS ters proksi salgysyny ulanyp bilersiňiz.",
  primaryVpn: "Esasy VPN domeni ýa-da IP",
  backupVpn: "Ätiýaçlyk VPN domeni ýa-da IP",
  hostPlaceholder: "vpn.example.com ýa-da IP",
  backupPlaceholder: "Ätiýaçlyk domen ýa-da IP",
  port: "Port",
  backupPort: "Ätiýaçlyk port",
  activeServer: "Profilde birinji görkezilýän serwer",
  primary: "Esasy",
  backup: "Ätiýaçlyk",
  saveServers: "Abunalygy we serwerleri ýatda sakla",
  dnsServers: "DNS serwerleri",
  dnsHelp: "Her setire bir IPv4 ýa-da IPv6 salgysyny giriziň",
  saveDns: "DNS sazlamalaryny ýatda sakla",
  vpnService: "VPN hyzmaty",
  serviceCheckNote: "Gaýtadan işe girizmezden öň sazlamalary barlaň.",
  checkConfig: "Sazlamalary barla",
  restartVpn: "VPN-i gaýtadan işe giriz",
  changePanelPassword: "Paneliň parolyny üýtget",
  currentPassword: "Paneliň häzirki paroly",
  newPassword: "Täze parol",
  newPasswordPlaceholder: "Täze paroly giriziň",
  updatePanelPassword: "Paneliň parolyny täzele",
  adminActions: "DOLANDYRYJYNYŇ AMALLARY",
  recentActivity: "Soňky hereketler",
  refresh: "Täzele",
  activityLoading: "Hereketler ýüklenýär…",
  vpnLogs: "VPN hyzmatynyň ýazgylary",
  chooseExpiry: "Möhleti nähili bellemek isleýärsiňiz?",
  save: "Ýatda sakla",
  unlimitedDate: "Çäksiz",
  unknown: "Näbelli",
  serviceStartUnknown: "Başlanan wagty elýeterli däl",
  notConfigured: "Sazlanmadyk",
  noLogs: "Heniz ýazgy ýok.",
  noCustomers: "Heniz müşderi ýok. Ilkinji hasaby goşuň.",
  noActivity: "Dolandyryjynyň hereketleri entek ýok.",
  done: "Bolýar",
  active: "Işjeň",
  disabled: "Duruzylan",
  stop: "Duruz",
  extend: "Möhleti uzalt",
  enable: "Işe giriz",
  unavailable: "Elýeterli däl",
  term: "Möhlet",
  deviceLimitAction: "Enjam çägi",
  password: "Parol",
  delete: "Poz",
  confirmDelete: "«{user}» hasaby pozulsynmy?",
  confirmDisable: "«{user}» hasaby duruzylsynmy?",
  confirmRestart: "VPN hyzmaty gaýtadan işe girizilsinmi? Häzir birigen ulanyjylaryň birikmesi kesiler.",
  passwordPrompt: "«{user}» üçin täze VPN paroly",
  passwordInvalid: "Parol boş bolmaly däl we 128 nyşandan geçmeli däl.",
  expiryInvalid: "Möhlet 1–3650 gün aralygynda bolmaly.",
  dateRequired: "Gutarýan senesini saýlaň.",
  createdCopied: "Müşderi goşuldy. Giriş maglumatlary we profil göçürildi.",
  customerAdded: "Müşderi goşuldy.",
  limitUpdated: "Bir wagtda birigip bilýän enjamlaryň çägi täzelendi.",
  customerDeleted: "Müşderi pozuldy.",
  enabledToast: "Hasap işe girizildi.",
  disabledToast: "Hasap duruzyldy.",
  expiryUpdated: "Abunalyk möhleti täzelendi.",
  passwordUpdated: "VPN paroly täzelendi.",
  dnsSaved: "DNS sazlamalary ýatda saklandy.",
  serversSaved: "Abunalyk we serwerler ýatda saklandy.",
  configValid: "Sazlamalar dogry.",
  vpnRestarted: "VPN hyzmaty gaýtadan işe girizildi.",
  creating: "Döredilýär…",
  unlimitedTerm: "Çäksiz",
  expiryTitle: "Abunalyk möhleti · {user}",
  unnamed: "Ulanyjy",
  copyCredentials: "Ulanyjy ady – {user}\nVPN paroly – {password}\nBir wagtda birigip bilýän enjamlaryň çägi – {limit}\nŞahsy AnyConnect gurnama salgysy – {url}",
  eventAdd: "Müşderi döredildi",
  eventDelete: "Müşderi pozuldy",
  eventDisable: "Müşderi duruzyldy",
  eventEnable: "Müşderi işe girizildi",
  eventExpiry: "Abunalyk möhleti täzelendi",
  eventPassword: "VPN paroly täzelendi",
  eventDns: "DNS sazlamalary üýtgedildi",
  eventRestart: "VPN hyzmaty gaýtadan işe girizildi",
  eventNetwork: "Abunalyk we VPN salgylary täzelendi",
  nodesTitle: "VPN serwerleri",
  nodeActive: "Işjeň VPN serweri",
  nodeStandby: "Ätiýaçlyk VPN serweri",
  nodeRouteHint: "Esasy paneli ýa-da taýýar node serwerini saýlap, ýatda saklaň. Müşderiler şol bir gurnama salgysynda Birik düwmesine basyp saýlanan serwere birigýärler.",
  nodePublished: "Gurnama salgysyndaky VPN salgysy",
  nodeLocal: "Sazlamalardaky VPN serweri",
  nodeNoStandby: "Sazlamalardaky ätiýaçlyk serwer",
  nodeFailover: "Ätiýaçlyk serwere geç",
  nodeAdd: "Node goş",
  nodeName: "Serweriň ady",
  nodeHost: "VPN we sertifikat üçin domen",
  nodeMakeKey: "Hasaba alyş açaryny döret",
  nodeCopyKey: "Açary göçür",
  nodeCopied: "Node açary göçürildi.",
  nodeKeyHint: "Täze VPS-de gurnama skriptini işlediň. Node saýlap, panel salgysyny we şu açary giriziň. TLS sazlamak üçin node serwerinde sudo any-node certificate buýrugyny işlediň.",
  nodeEmpty: "Heniz dolandyrylýan VPN node serweri ýok.",
  nodeReady: "Taýýar",
  nodePending: "Hasaba alynmagyna garaşylýar",
  nodeOffline: "Panelden aýryldy",
  nodeCertificate: "SSL-e garaşylýar",
  nodeVpn: "VPN hyzmatyny barla",
  nodeSyncing: "Hasaplar deňleşdirilýär",
  nodeLastSeen: "Soňky aragatnaşyk",
  nodeCertExpiry: "Sertifikatyň gutarýan senesi",
  nodeRoutingSaved: "VPN serweriniň saýlawy täzelendi.",
  nodeConfirmFailover: "Işjeň VPN serweri {name} serwerine çalşyrylsynmy? Müşderiler şol bir salgy bilen gaýtadan birigip bilerler.",
  nodeConfirmRemove: "{name} panelden aýrylsynmy? Hasaplary deňleşdirmek bes ediler. Müşderileriň soňky hasaba alnan trafik maglumatlary saklanar.",
  nodeRemoved: "Node aýryldy.",
  panelMenu: "Menýu",
  copySharedSetup: "Umumy gurnama salgysyny göçür",
  nodeReveal: "Hasaba alyş açary",
  nodeRecover: "Täze hasaba alyş açaryny döret",
  nodeKeyWaiting: "Node panele birigenden soň açar görkeziler.",
  nodeSaved: "Node ýatda saklandy. Açary görmek üçin göz nyşanyna basyň.",
  testServer: "Barlanjak VPN serweri",
  testLocal: "Esasy panel serweri",
  testEndpointDns: "DNS salgysyny çözmek",
  testEndpointTcp: "VPN TCP birikmesi",
  testEndpointTls: "TLS sertifikatyny barlamak",
  testExternal: "Ýerli barlaglar nodyň soňky hasabatyndan alyndy. Diňe ocserv we ocserv-worker faýllary deňeşdirilýär. UFW düzgüni daşarky UDP elýeterliligini tassyklamaýar.",
  nodeMetricsWait: "Görkezijilere garaşylýar. Şu VPS-de häzirki node gurnaýjysyny işlediň.",
  nodeVersion: "Node agenti",
  nodeUpdate: "Agenti täzele",
  nodeUpdateAvailable: "v{version} elýeterli",
  nodeUpdateCurrent: "Iň täze wersiýa",
  nodeUpdateConfirm: "«{name}» serweriniň dolandyryş agenti v{version} wersiýasyna täzelensinmi? VPN hereketlendirijisi üýtgemez.",
  nodeUpdateQueued: "Täzelenme nobata goşuldy",
  nodeUpdateRunning: "Täzelenýär",
  nodeUpdateVerifying: "VPN we hasaplaryň sinhronlaşmagy barlanýar",
  nodeUpdateInstalled: "Täzelenme gurnaldy",
  nodeUpdateFailed: "Täzelenme başa barmady",
  nodeUpdateExpired: "Node täzelenmäni tassyklamady",
  nodeUpdateBootstrap: "Panelden täzelemek üçin şu node serwerinde häzirki gurnaýjyny bir gezek işlediň.",
  nodeUpdateNoRelease: "Wersiýa barada maglumat ýok",
  tunnelTitle: "VPN tuneli",
  tunnelDomain: "Giriş şlýuzynyň VPN domeni",
  tunnelEnroll: "Giriş VPS-ini hasaba al",
  tunnelExit: "VPN çykyş serweri",
  tunnelIP: "Çykyş WireGuard IPv4",
  tunnelApply: "Çykyşy ulan",
  tunnelLocal: "Esasy panel serweri",
  tunnelDirect: "Tunel öçük · Göni VPN",
  tunnelWaiting: "Giriş VPS-ine garaşylýar",
  tunnelConfigure: "Müşderiniň VPN domenini hasaba alyň, soňra giriş VPS-inde gurnaýjyny --gateway bilen işlediň.",
  tunnelActive: "Işjeň çykyş · {name}",
  tunnelTesting: "Saýlanan çykyş barlanýar",
  tunnelTls: "Çykyş serweri şlýuzyň domeni üçin dogry sertifikat görkezip bilmedi.",
  tunnelCertificateHint: "VPN sertifikatyny almak we gurnamak üçin çykyş VPS-inde ({name}) buýrugy işlediň.",
  tunnelCertificateCopy: "TLS gurnama buýrugyny göçür",
  tunnelInstallerCopied: "Gurnama buýrugy göçürildi.",
  tunnelPublic: "Şlýuzyň domenine daşarky TLS elýeterliligi tassyklanmady. DNS we şlýuzyň gorag diwaryny barlaň.",
  tunnelRoute: "Şlýuz WireGuard arkaly çykyş serwerine ýetip bilmedi.",
  tunnelFirewall: "Şlýuz ugrukdyrma düzgünlerini ulanyp bilmedi.",
  tunnelConfirm: "VPN çykyşy {name} serwerine çalşyrylsynmy? Häzirki sessiýalar gaýtadan birikmeli bolup biler.",
  tunnelKeyHint: "Giriş VPS-i --gateway gurnamasynda şu açary sorar.",
  tunnelCopied: "Şlýuzyň açary göçürildi.",
  tunnelCurrentExit: "Häzirki çykyş",
  tunnelDirectNow: "Göni birikme",
  tunnelReady: "Çykyşy saýlamaga taýýar",
  tunnelNotConfigured: "Şlýuzyň domenini hasaba al",
  tunnelSaving: "Ýatda saklanýar…",
  tunnelSaved: "Çykyş haýyşy ýatda saklandy.",
  tunnelRegistered: "Şlýuzyň domeni ýatda saklandy.",
  tunnelGateway: "Giriş VPS-i",
  tunnelSetupMode: "Gurnama",
  tunnelAutomatic: "Esasy panele awtomatik tunel",
  tunnelManual: "WireGuard-y el bilen sazlamak",
  tunnelHubHint: "Esasy panel VPS-inde tunel çykyşyny bir gezek taýýarlaň, soňra täzeläň.",
  tunnelHubCopy: "Esasy paneliň gurnama buýrugyny göçür",
  tunnelPublicIp: "Şlýuzyň daşarky IPv4 salgysy",
  tunnelGatewayCopy: "Şlýuzyň gurnama buýrugyny göçür",
  tunnelCertificatePending: "TLS sertifikaty taýýarlanýar",
  tunnelHubCertificateError: "Sertifikat alnyp bilinmedi. Şlýuzyň TCP 80 portuny we DNS A ýazgysyny barlaň.",
  tunnelHubCertificateInstallError: "Sertifikat alyndy, emma esasy VPN hyzmatyna ýüklenmedi. Esasy serwerde userrtm-tunnel-hub hyzmatynyň ýazgylaryny barlaň.",
  tunnelAdd: "Tunel goş",
  tunnelRemovalLabel: "Aýrylýar",
  tunnelForceRemove: "Paneldäki ýazgyny aýyr",
  tunnelForceConfirm: "Hasaba alyş we açar derrew ýatyrylar. Şlýuz panele birigip, ýatyryş habaryny alýança ugrukdyrma dowam edip biler.",
  tunnelQueued: "Ýatda saklandy · Şlýuza garaşylýar",
  tunnelGatewayCheck: "WireGuard we çykyş serweri barlanýar",
  tunnelPublicCheck: "Şlýuza daşarky elýeterlilik barlanýar",
  tunnelDone: "Tunel işe girizildi",
  tunnelDoneDetails: "Gurnama salgysyny täzeden açyň. Täze VPN birikmeleri şlýuzyň domenini ulanýar.",
  tunnelSelectDetails: "Şlýuzyň domenini ulanmak üçin Işjeň VPN serweri bölüminde VPN tunelini saýlap, ýatda saklaň.",
  tunnelOffDone: "Tunel öçürildi",
  tunnelFailed: "Çykyş tassyklanmady",
  tunnelUnconfirmed: "Barlag jogaby gijikýär",
  tunnelUnconfirmedDetails: "Şlýuz heniz netije ibermedi. Birikmesini barlap, täzeden synanyşyň.",
  tunnelStepSaved: "Haýyş",
  tunnelStepGateway: "WireGuard we çykyş",
  tunnelStepPublic: "Daşarky elýeterlilik we TLS",
  tunnelRetry: "Täzeden synanyş",
  tunnelPeer: "Bu IP üçin WireGuard ýoldaşy ýok. Aşakda çykyş serweriniň açyk açaryny giriziň we täzeden synanyşyň.",
  tunnelExitKey: "Çykyşyň WireGuard açyk açary",
  tunnelExitKeyHint: "Çykyş serwerinde sudo wg show userrtm public-key buýrugyny işlediň. Ýoldaş eýýäm sazlanan bolsa, boş goýuň.",
  tunnelExitKeyUpdate: "Ýoldaşy panelden goşmak üçin giriş VPS-ini täzeläň.",
  tunnelPeerConfig: "WireGuard ýoldaşy ýatda saklanmady. Açary we IP salgysyny barlaň.",
  tunnelRemoveTitle: "VPN tunelini aýyr",
  tunnelRemoveConfirm: "Şlýuzyň domeni aýrylar we hasaba alyş açary ýatyrylar. Tunel arkaly birigen müşderilere gaýtadan birikmek gerek bolup biler.",
  tunnelRemoving: "Aýrylýar · Şlýuza garaşylýar",
  tunnelRemoved: "Tuneliň ýazgysy aýryldy.",
  tunnelRemoveFailed: "Tuneliň ýazgysyny aýryp bolmady",
  tunnelRemoveWait: "Şlýuz aýrylmagyny heniz tassyklamady.",
  tunnelHandshake: "Ýakynda WireGuard birikmesi bolmady. 51820/UDP elýeterliligini we ýoldaş açarlaryny barlaň.",
  tunnelDns: "Şlýuz üçin daşarky IPv4 salgysy tapylmady. DNS A ýazgysyny barlaň.",
  tunnelPublicTcp: "Şlýuz 443/TCP arkaly elýeterli däl. DNS salgysyny we gorag diwaryny barlaň.",
  tunnelPublicTls: "Şlýuza birikildi, emma TLS sertifikaty şu domen üçin tassyklanmady.",
  tunnelRouteDetails: "Çykyşyň WireGuard IP salgysynda VPN porty elýeterli däl. ocserv diňleýjisini we çykyş serweriniň gorag diwaryny barlaň.",
  nodeTest: "Barlaglar",
  nodeRam: "RAM",
  nodeCpu: "CPU",
  nodeTraffic: "VPN traffigi",
  nodeSessions: "Açyk sessiýalar",
};
const tunnelDiagnosticWords = {
  tunnelOptions: ['Tünel ayarları','Tunnel settings','Настройки туннеля','Tunel sazlamalary'],
  tunnelChooseAccess: ['Müşterileri bu girişe ayırmak için aşağıdaki kartta Müşteri ata’yı seç. Genel VPN erişimini değiştirmen gerekmez.','Choose Assign on the card below to reserve this gateway for selected customers. The shared VPN settings can stay as they are.','Чтобы выделить шлюз для выбранных клиентов, нажмите «Назначить» в карточке ниже. Общие настройки VPN менять не нужно.','Bu girişi saýlanan müşderilere bellemek üçin aşakdaky kartada Müşderi belle düwmesine basyň. Umumy VPN sazlamalaryny üýtgetmegiň geregi ýok.'],
  tunnelStartHelp: ['Yeni bir giriş VPS’i kullan. Domainin A kaydını bu sunucunun IPv4 adresine yönlendir. Mevcut müşterilerin otomatik taşınmaz.','Use a separate gateway VPS. Point the domain’s A record to its IPv4 address. Existing customers stay where they are.','Используйте отдельный VPS для входа. Направьте A-запись домена на его IPv4. Назначения клиентов сохранятся.','Täze giriş VPS-ini ulanyň. Domeniň A ýazgysyny onuň IPv4 salgysyna gönükdiriň. Müşderiler awtomatik geçirilmez.'],
  tunnelInstallHelp: ['Kurulum komutunu yalnızca yeni giriş VPS’inde çalıştır. Terminal istediğinde bu tünelin kayıt anahtarını gir.','Run the setup command only on the new gateway VPS. Enter this tunnel’s registration key when prompted.','Выполните команду установки только на новом входном VPS. При запросе введите ключ регистрации этого туннеля.','Gurnama buýrugyny diňe täze giriş VPS-inde işlediň. Soralsa, şu tuneliň hasaba alyş açaryny giriziň.'],
  generalRouteHeading: ['Genel VPN erişimi','General VPN access','Общий доступ к VPN','Umumy VPN elýeterliligi'],
  generalProfileAddress: ['Ortak kurulum bağlantısındaki adres','Shared setup address','Адрес в общей ссылке установки','Umumy gurnama baglanyşygynyň salgysy'],
  generalRouteHelp: ['Bu seçim yalnızca özel tünel veya node ataması olmayan müşteriler için geçerlidir.','Only unassigned accounts use these settings. Use a tunnel card to move customers.','Настройки действуют только для клиентов без назначений. Переносите клиентов в карточке туннеля.','Bu sazlama diňe tunel bellenmedik hasaplar üçin. Müşderileri geçirmek üçin tunel kartasyny ulan.'],
  tunnelMoveCustomers: ['Müşteri taşı','Move customers','Перенести клиентов','Müşderi geçir'],
  tunnelAssignedCount: ['Atanan','Assigned','Назначено','Bellenen'],
  tunnelOnlineCount: ['Çevrimiçi','Online','В сети','Onlaýn'],
  tunnelSessionsCount: ['Oturum','Sessions','Сеансы','Sessiýa'],
  tunnelWgOk: ['Bağlı','Connected','Подключён','Birikdirilen'],
  tunnelWgDown: ['Bağlantı yok','No connection','Нет связи','Baglanyşyk ýok'],
  tunnelNoStats: ['Veri yok','No data','Нет данных','Maglumat ýok'],
  tunnelWgTotals: ['WireGuard sayaçları','WireGuard counters','Счётчики WireGuard','WireGuard hasaplaýjylary'],
  tunnelWgTotalsHelp: ['Giriş VPS’inin aldığı ve gönderdiği toplam veri. WireGuard yeniden başlatıldığında sıfırlanabilir.','Bytes received and sent by the gateway. Counters may reset when WireGuard restarts.','Объём принятых и отправленных шлюзом данных. При перезапуске WireGuard счётчики могут сброситься.','Giriş VPS-iniň alan we iberen maglumatlary. WireGuard täzeden başlanda hasaplaýjylar nollanyp biler.'],
  tunnelAwaiting: ['Kurulum bekliyor','Setup pending','Ожидает установки','Gurnama garaşylýar'],
  tunnelSyncOff: ['İletişim yok','No heartbeat','Нет отклика','Aragatnaşyk ýok'],
  tunnelLoadingError: ['Tünel bilgileri alınamadı. Yenile ve tekrar dene.','Cannot load the tunnel. Refresh and retry.','Не удалось загрузить данные туннеля. Обновите и повторите.','Tunel maglumatlary alynmady. Täzeläp gaýtadan synanyşyň.'],
  tunnel_private: ['Bu tünel yalnızca atanmış müşterilere açık. Genel erişim için başka bir sunucu seç.','This tunnel is reserved for assigned customers. Choose a different server for general access.','Этот туннель доступен только назначенным клиентам. Выберите другой сервер для общего доступа.','Bu tunel diňe bellenen müşderiler üçin. Umumy giriş üçin başga serweri saýlaň.'],
  tunnel_domain_invalid: ['Geçerli bir giriş domaini yaz.','Enter a valid gateway domain.','Введите корректный домен шлюза.','Dogry giriş domenini ýazyň.'],
  tunnel_domain_used: ['Bu domain zaten kullanımda. Yeni giriş için farklı bir domain yaz.','This domain is already in use. Enter a different domain.','Этот домен уже используется. Укажите другой домен.','Bu domen ulanylýar. Başga domen ýazyň.'],
  tunnel_ip_invalid: ['Yeni VPS’in genel IPv4 adresini kontrol et.','Check the new VPS public IPv4 address.','Проверьте публичный IPv4 нового VPS.','Täze VPS-iň daşarky IPv4 salgysyny barlaň.'],
  tunnel_ip_used: ['Bu IPv4 zaten bir tünele kayıtlı. Yeni giriş VPS’inin adresini yaz.','This address is registered to another tunnel. Enter the new gateway IPv4.','Этот IPv4 уже закреплён за туннелем. Введите адрес нового шлюза.','Bu IPv4 başga tunele degişli. Täze VPS-iň salgysyny ýazyň.'],
  tunnel_ip_dns: ['Alan adının A kaydı henüz yeni IPv4 adresiyle eşleşmiyor. DNS kayıtlarını kontrol edip tekrar dene.','The A record does not yet match the new IPv4 address. Check DNS and retry.','A-запись ещё не совпадает с новым IPv4. Проверьте DNS и повторите попытку.','Domeniň A ýazgysy täze IPv4 salgysyna gabat gelenok. DNS ýazgylaryny barlap gaýtadan synanyşyň.'],
  tunnel_ip_same: ['Bu IP zaten kayıtlı. VPS’i yeniden kurduysan yeni VPS seçeneğini kullan.','This IP is already registered. For a rebuilt VPS, select the new VPS option.','Этот IP уже зарегистрирован. После переустановки выберите новый VPS.','Bu IP eýýäm bellige alnan. VPS-i täzeden gurnan bolsaňyz, täze VPS-i saýlaň.'],
  gatewayCurrentIp: ['Kayıtlı giriş IPv4 adresi','Registered gateway IPv4','Текущий IPv4 шлюза','Hasaba alnan giriş IPv4 salgysy'],
  gatewayChangeIp: ['Giriş IP’sini değiştir','Change gateway IP','Изменить IP шлюза','Giriş IP salgysyny üýtget'],
  gatewayNewIp: ['Yeni giriş IPv4 adresi','New gateway IPv4','Новый IPv4 шлюза','Täze giriş IPv4 salgysy'],
  gatewaySameVps: ['Aynı VPS, sadece IP değişti','Same VPS, IP only','Тот же VPS, смена IP','Şol VPS, diňe IP üýtgedi'],
  gatewayNewVps: ['Yeni VPS, tüneli yeniden kur','New VPS, set up tunnel again','Новый VPS, настроить туннель','Täze VPS, tuneli täzeden gur'],
  gatewayIpHint: ['Önce {name} için DNS A kaydını yeni IP’ye yönlendir. Müşteri atamaları ve erişim kuralları korunur.','Point the DNS A record for {name} to the new IP first. Customer assignments and access rules stay in place.','Сначала укажите новый IP в A-записи {name}. Назначения клиентов и правила доступа сохранятся.','Ilki {name} domeniniň DNS A ýazgysyny täze IP salgysyna gönükdiriň. Müşderiler we giriş düzgünleri saklanar.'],
  gatewayIpConfirm: ['Mevcut WireGuard anahtarı korunur. Yeniden kurulum gerekmez.','The WireGuard key stays the same. No installation is needed.','Ключ WireGuard сохранится. Повторная установка не нужна.','WireGuard açary saklanar. Täzeden gurnamak gerek däl.'],
  gatewayStageVps: ['Yeni kayıt anahtarı oluştur','Create new enrollment key','Создать ключ регистрации','Täze bellige alyş açaryny döret'],
  gatewayStageConfirm: ['Müşteri atamaları korunur. Yeni VPS bu anahtarla ilk kez bağlandığında eski VPS’in yetkisi kaldırılır. Bu tüneldeki oturumlar kesilebilir.','Customers stay assigned. When the new VPS first checks in with this key, the old VPS loses access. Sessions on this tunnel may disconnect.','Клиенты останутся в туннеле. При первом подключении нового VPS с этим ключом старый VPS потеряет доступ. Сеансы этого туннеля могут прерваться.','Müşderiler şol tunelde galar. Täze VPS şu açar bilen ilkinji gezek birikende köne VPS-iň ygtyýary aýrylar. Şu tuneldäki birikmeler kesilip biler.'],
  gatewayWaitingVps: ['Yeni VPS bekleniyor · {ip}','Waiting for the new VPS · {ip}','Ожидание нового VPS · {ip}','Täze VPS-e garaşylýar · {ip}'],
  gatewayVpsPorts: ['Yeni VPS’te 80/TCP ve 443/TCP+UDP portları boş ve erişilebilir olmalı.','On the new VPS, ports 80/TCP and 443/TCP+UDP must be free and reachable.','На новом VPS порты 80/TCP и 443/TCP+UDP должны быть свободны и доступны.','Täze VPS-de 80/TCP we 443/TCP+UDP portlary boş we elýeterli bolmaly.'],
  gatewaySetupHelp: ['Aşağıdaki giriş kurulum komutunu yeni VPS’te çalıştır. İstendiğinde Kayıt anahtarı düğmesinden alacağın yeni anahtarı gir. Son geçiş zamanı {time}.','Run the gateway install command below on the new VPS. When prompted, use the new key from the enrollment key button. Switch by {time}.','Выполните команду установки шлюза ниже на новом VPS. По запросу введите новый ключ регистрации с помощью кнопки ниже. Срок перехода до {time}.','Aşakdaky giriş gurnama buýrugyny täze VPS-de işlediň. Soralsa bellige alyş düwmesinden täze açary alyp giriziň. Geçiş möhleti {time}.'],
  gatewaySettingsEvent: ['Tünel giriş ayarları güncellendi','Tunnel gateway settings updated','Настройки шлюза туннеля обновлены','Tuneliň giriş sazlamalary täzelendi'],
  gatewayCancelVps: ['Geçişi iptal et','Cancel VPS change','Отменить смену VPS','VPS çalşygyny ýatyr'],
  gatewayCancelConfirm: ['Yeni kayıt anahtarı iptal edilir. Mevcut VPS kaydı ve müşteri atamaları korunur.','This revokes the new key and keeps the existing VPS and customer assignments.','Новый ключ будет отозван. Текущий VPS и назначения клиентов сохранятся.','Täze açar ýatyrylar. Häzirki VPS we müşderileriň sazlamalary saklanar.'],
  sourceManage: ['Taşı veya ayır','Move or detach','Перенести или убрать','Geçir ýa-da aýyr'],
  sourceHere: ['Üyeleri düzenle','Edit members','Изменить состав','Agzalary üýtget'],
  sourceTransfer: ['Başka tünele taşı','Move to another tunnel','Перенести в другой туннель','Başga tunele geçir'],
  sourceDetach: ['Yalnız bu tünelden ayır','Remove from this tunnel only','Убрать только из этого туннеля','Diňe şu tunelden aýyr'],
  sourceDestination: ['Hedef tünel','Destination tunnel','Новый туннель','Geçiriljek tunel'],
  sourceChoose: ['Tünel seç','Choose a tunnel','Выберите туннель','Tunel saýla'],
  sourceNone: ['Hazır hedef yok. Başka bir tünelde müşteri atamasını etkinleştir ve bağlantıyı kontrol et.','No destination is ready. Enable assignments on another tunnel and check its connection.','Нет доступных туннелей. Включите назначения на другом туннеле и проверьте связь.','Taýýar tunel ýok. Başga tunelde müşderi bellemegi açyp, birikmäni barla.'],
  sourceKeep: ['Yalnız bu tünelin ataması değişir. Diğer tüneller korunur.','Only this assignment changes. Other tunnels are kept.','Меняется только это назначение. Другие туннели сохранятся.','Diňe şu tuneliň belligi üýtgär. Beýleki tuneller saklanar.'],
  sourceDeleteHint: ['Tüneli silmek için “Tüm tüneller” izinli müşterileri seçmene gerek yok.','You can leave customers with all-tunnel access unselected when deleting this tunnel.','Для удаления туннеля не нужно выбирать клиентов с доступом ко всем туннелям.','Tuneli pozmak üçin ähli tunellere rugsady bolan müşderileri saýlamak hökman däl.'],
  sourceDirect: ['Yalnız doğrudan atananları seç','Select direct assignments only','Только прямые назначения','Diňe göni bellenenleri saýla'],
  sourceAll: ['Tümünü seç','Select all','Выбрать всех','Ählisini saýla'],
  sourceLast: ['Bu tüneli kaldırırsan başka erişimi olmayan {count} müşteri genel VPN erişimine geçecek.','Removing this tunnel will grant general VPN access to {count} customers with no other access.','Общий доступ к VPN получат клиенты без других подключений ({count}).','Bu tunel aýrylsa, başga rugsady bolmadyk {count} müşderä umumy VPN elýeterliligi berler.'],
  sourceWild: ['“Tüm tüneller” izni olan {count} müşteri seçtin. Bu hesaplar yalnızca listede kalan tünellere erişebilir. Yeni tüneller otomatik eklenmez.','You selected {count} customers with all-tunnel access. They will keep only the listed tunnels. Future tunnels will not be added automatically.','Выбрано клиентов с доступом ко всем туннелям — {count}. Останутся только указанные туннели. Новые туннели не добавятся автоматически.','Ähli tunellere rugsatly {count} müşderi saýladyň. Diňe sanawda galan tunellere rugsat berler. Täze tuneller awtomatik goşulmaz.'],
  sourceBlocked: ['Önce doğrudan atanan {count} müşteriyi taşı veya bu tünelden ayır.','First move or detach the {count} directly assigned customers.','Сначала перенесите или уберите клиентов с прямым назначением ({count}).','Ilki göni bellenen {count} müşderini geçir ýa-da şu tunelden aýyr.'],
  sourceClear: ['Doğrudan atanan müşteri kalmadı. Tüneli genel erişime açmadan silebilirsin.','No direct assignments remain. You can delete the tunnel without opening it to general access.','Прямых назначений нет. Туннель можно удалить, не открывая общий доступ.','Göni bellenen müşderi galmady. Tuneli umumy elýeterlilige açman pozup bilersiň.'],
  sourceWildKeep: ['“Tüm tüneller” izinli {count} hesap diğer tünellere erişmeye devam eder.','The {count} accounts with all-tunnel access keep access to other tunnels.','Клиенты с доступом ко всем туннелям ({count}) сохранят доступ к другим туннелям.','Ähli tunellere rugsatly {count} hasap beýleki tunellere hem girip biler.'],
  sourceWildLast: ['Bu, “Tüm tüneller” izinli müşterilerin son tüneli. Önce başka bir tünel ekle veya erişimlerini değiştir.','This is the last tunnel for customers with all-tunnel access. Add an alternative or change their access first.','Это последний туннель для клиентов с доступом ко всем туннелям. Сначала добавьте другой или измените доступ.','Bu ähli tunellere rugsatly müşderileriň soňky tuneli. Ilki başga tunel goş ýa-da rugsatlaryny üýtget.'],
  sourceDefault: ['Yeni müşteriler için varsayılan tünel seçimi de kaldırılacak.','This also clears the default tunnel for new customers.','Выбор туннеля по умолчанию для новых клиентов будет сброшен.','Täze müşderiler üçin deslapky tunel saýlawy hem aýrylar.'],
  sourceReplace: ['Silmeden önce VPS değişimini tamamla veya iptal et.','Finish or cancel the gateway replacement before deletion.','Перед удалением завершите или отмените замену VPS.','Pozmazdan öň VPS çalşygyny tamamla ýa-da ýatyr.'],
  tunnel_limit: ['16 tünel kaydına ulaştın.','All 16 gateway slots are in use.','Достигнут предел в 16 шлюзов.','16 tunel çägine ýetildi.'],
  tunnel_hub_required: ['Ana panelde WireGuard çıkışını kur ve yenile.','Set up the WireGuard hub on the main server and refresh.','Настройте WireGuard на основном сервере и обновите страницу.','Esasy serwerde WireGuard çykyşyny gurup, sahypany täzeläň.'],
  tunnelMembers: ['Tünel müşterileri','Tunnel customers','Клиенты туннелей','Tunel müşderileri'],
  customerTunnel: ['Müşteri tüneli','Customer tunnel','Туннель клиента','Müşderiniň tuneli'],
  presenceTitle: ['Sunucu dağılımı','Customers by server','Клиенты по серверам','Serwerler boýunça müşderiler'],
  presenceKeys: ['Anahtarlar','Keys','Ключи','Açarlar'],
  presenceClose: ['Kapat','Close','Закрыть','Ýap'],
  presenceSearch: ['Müşteri veya sunucu ara','Find a customer or server','Найти клиента или сервер','Müşderi ýa-da serwer gözle'],
  presenceLocal: ['Ana sunucu · Doğrudan','Main server · Direct','Основной сервер · Напрямую','Esasy serwer · Göni'],
  presenceUnknown: ['Giriş belirlenemedi','Unknown gateway','Вход не определён','Giriş belli däl'],
  presenceGeneral: ['Tünel atanmamış','No assigned tunnel','Без назначенного туннеля','Tunel bellenmedik'],
  presenceHintOnline: ['Bağlantılar kullanıldıkları girişte görünür. Birden çok sunucuya bağlı müşteri toplamda bir kez sayılır.','Sessions are grouped by their actual entry point. Each customer counts once in the total, even on multiple servers.','Сеансы сгруппированы по точке входа. В общем числе каждый клиент учитывается один раз.','Baglanyşyklar ulanylýan giriş boýunça görkezilýär. Birnäçe serwere baglanan müşderi jemi sanda bir gezek hasaplanýar.'],
  presenceHintAssigned: ['Hesaplar atandıkları tünele göre listelenir. Anlık bağlantıları görmek için Çevrimiçi’yi aç.','Accounts are grouped by assigned tunnel. Open Online for live connections.','Клиенты сгруппированы по назначенному туннелю. Подключения показаны во вкладке «В сети».','Hasaplar bellenen tunel boýunça görkezilýär. Häzirki baglanyşyklary Onlaýn bölüminde görüň.'],
  presencePartial: ['Bazı sunuculardan güncel veri alınamadı. Yalnızca doğrulanan bağlantılar sayıldı.','Some servers have no recent data. Only confirmed sessions are counted.','Часть серверов не ответила. Учтены только подтверждённые подключения.','Käbir serwerlerden täze maglumat alynmady. Diňe tassyklanan baglanyşyklar hasaplandy.'],
  presenceError: ['Güncel liste alınamadı. Yenile düğmesiyle tekrar dene.','Cannot load the current list. Use Refresh to try again.','Не удалось получить список. Нажмите «Обновить».','Täze sanawy alyp bolmady. Täzelemek üçin gaýtadan synanyşyň.'],
  presenceNoData: ['Veri alınamadı','Unavailable','Нет данных','Maglumat ýok'],
  presenceNoOnline: ['Şu an bağlı müşteri yok.','No customers are online.','Сейчас нет подключений.','Häzir baglanan müşderi ýok.'],
  presenceEmpty: ['Bu grupta müşteri yok.','No customers in this group.','В группе нет клиентов.','Bu toparda müşderi ýok.'],
  presenceSelected: ['Atanan tünel','Assigned tunnel','Назначенный туннель','Bellenen tunel'],
  presenceNode: ['VPN node','VPN node','VPN-узел','VPN hyzmat serweri'],
  presenceTraffic: ['Açık oturumların trafiği','Active session traffic','Трафик текущих сеансов','Açyk sessiýalaryň traffigi'],
  presenceMeasured: ['{n}/{total} oturum ölçüldü','{n}/{total} sessions measured','Учтено сеансов {n}/{total}','{n}/{total} sessiýa ölçeldi'],
  presenceDeviceLimit: ['İlk 10 oturum gösteriliyor','Showing the first 10 sessions','Показаны первые 10 сеансов','Ilkinji 10 sessiýa görkezilýär'],
  deviceTitle: ["Bu cihazdan hız testi","Speed from this device","Скорость с этого устройства","Şu enjamdan tizlik synagy"],
  deviceHint: ["Tarayıcıdan panele HTTPS üzerinden yaklaşık 2,5 MiB aktarır. VPN açıkken ve kapalıyken karşılaştır. Panel adresi VPN dışında kalabilir.","Transfers about 2.5 MiB to and from this panel over HTTPS. Compare with VPN on and off. The panel address may bypass the VPN.","Передаёт около 2,5 МиБ между браузером и панелью по HTTPS. Сравните с VPN и без него. Адрес панели может идти в обход VPN.","Brauzer bilen paneliň arasynda HTTPS arkaly takmynan 2,5 MiB geçirilýär. VPN açyk we ýapyk wagty deňeşdiriň. Paneliň salgysy VPN-den geçmezligi mümkin."],
  deviceStart: ["Hızı ölç","Measure speed","Измерить скорость","Tizligi ölçe"],
  deviceStop: ["Durdur","Stop","Остановить","Duruz"],
  deviceCancelled: ["Ölçüm durduruldu.","Measurement stopped.","Измерение остановлено.","Ölçeg duruzyldy."],
  probeProblem: ["Ölçüm tamamlanamadı. Bir dakika sonra tekrar dene.","Measurement failed. Try again in one minute.","Измерение не удалось. Повторите через минуту.","Ölçeg tamamlanmady. Bir minutdan gaýtalaň."],
  qualityWait: ["Ölçülüyor…","Measuring…","Измерение…","Ölçenýär…"],
  qualityDown: ["İndirme","Download","Скачивание","Ýüklemek"],
  qualityUp: ["Yükleme","Upload","Отправка","Ýük ugratmak"],
  qualityRtt: ["Gecikme","Latency","Задержка","Gijikme"],
  qualitySpread: ["Gecikme değişimi","Delay variation","Колебание задержки","Gijikmäniň üýtgemegi"],
  qualityLoss: ["ICMP kaybı","ICMP loss","Потери ICMP","ICMP ýitgisi"],
  qualityOpen: ["Ölç","Test","Проверить","Barla"],
  qualityTitle: ["Oturum kalitesi","Session quality","Качество сеанса","Sessiýanyň hili"],
  flowHandshake: ["Oturum açılışında", "Negotiated", "Согласовано", "Ylalaşylan"],
  flowTun: ["Tünel ↓ / ↑", "Tunnel ↓ / ↑", "Туннель ↓ / ↑", "Tunel ↓ / ↑"],
  flowTcp: ["TCP ↓ / ↑", "TCP ↓ / ↑", "TCP ↓ / ↑", "TCP ↓ / ↑"],
  flowBoth: ["İki yönlü trafik", "Two-way traffic", "Двусторонний трафик", "Iki taraplaýyn trafik"],
  flowDown: ["Yalnız cihaza doğru", "Only towards device", "Только к устройству", "Diňe enjama tarap"],
  flowUp: ["Yalnız cihazdan", "Only from device", "Только от устройства", "Diňe enjamdan"],
  flowIdle: ["Trafik görülmedi", "No traffic observed", "Трафика не было", "Trafik görünmedi"],
  flowUnknown: ["Ölçülemedi", "Not measured", "Нет данных", "Ölçäp bolmady"],
  flowPartial: ["Kısmi yanıt", "Partial reply", "Частичный ответ", "Bölekleýin jogap"],
  flowWindow: ["Veri akışı", "Data flow", "Передача данных", "Maglumat akymy"],
  flowNote: ["↓ sunucudan cihaza giden veridir. Teslim alındığını göstermez. TCP sayacı kontrol mesajlarını da içerir. Videonun hangi kanaldan geçtiği belirsiz.", "↓ counts data sent towards the device. Receipt is unverified. TCP includes control messages. The video transport is unknown.", "↓ показывает отправку к устройству. Доставка не подтверждена. TCP включает служебный трафик. Канал видео неизвестен.", "↓ enjama ugradylan maglumat. Gowuşandygy tassyklanmady. TCP dolandyryş habarlaryny hem öz içine alýar. Wideonyň kanaly näbelli."],
  flowCompare: ["Aynı girişte son iki ölçüm", "Latest pair on this gateway", "Последняя пара на этом входе", "Şu girişdäki soňky iki ölçeg"],
  flowGuide: ["Videoyu aynı cihazda ve ağda oynatırken ölç. Tek oturumu açık tut. Aynı girişte DTLS ve yalnız TCP ile üç dakika içinde ölçersen iki sonucu bu pencerede görebilirsin.", "Measure while playing the same video on one device and network. Keep one session. Test DTLS and TCP only on the same gateway within three minutes to compare here.", "Запусти одно видео на том же устройстве и в той же сети. Оставь один сеанс. Сравни DTLS и только TCP на одном входе за три минуты в этом окне.", "Şol bir enjamda we ulgamda şol wideony açyp ölçe. Bir sessiýany sakla. Şol bir girişde üç minudyň içinde DTLS we diňe TCP arkaly ölçäp şu ýerde deňeşdir."],
  qualityHint: [
    'Oturum testi en fazla iki bağlantıyı ölçer. Video testi için bu girişte tek oturum aç ve kendi cihazında video oynat. İki test de trafik sayaçlarını ve ICMP yanıtlarını ölçer. VPN ayarları değişmez.',
    'Test up to two sessions, or play a video on your own device with one session on this gateway for the video test. Both tests read traffic counters and check ICMP replies. VPN settings stay unchanged.',
    'Обычный тест проверяет до двух сеансов. Для теста видео оставь один сеанс на этом входе и включи видео на своём устройстве. Оба теста проверяют счётчики трафика и ответы ICMP. Настройки VPN сохраняются.',
    'Sessiýa synagy ikä çenli birikmäni barlaýar. Wideo synagy üçin şu girişde bir sessiýa açyp, öz enjamyňda wideo goýber. Iki synag hem trafik hasaplaýjylaryny we ICMP jogaplaryny barlaýar. VPN sazlamalary üýtgemeýär.'
  ],
  videoProbeStart: ['Video ve MTU testi','Video and MTU test','Тест видео и MTU','Wideo we MTU synagy'],
  videoProbeWait: ['Video oynarken paketler sınanıyor…','Testing packet sizes while the video plays…','Проверяем размеры пакетов во время видео…','Wideo gidýärkä paketleriň ölçegleri barlanýar…'],
  videoProbeSingle: ['Bu girişte tek oturumla tekrar dene.','Try again with one session on this gateway.','Повтори с одним сеансом на этом входе.','Şu girişde bir sessiýa bilen gaýtala.'],
  videoProbeOk: ['Tünel MTU boyutundaki tüm denemeler yanıt aldı.','All probes at the tunnel MTU received replies.','Получены все ответы при размере MTU туннеля.','Tuneliň MTU ölçegindäki ähli synaglara jogap geldi.'],
  videoProbeSmaller: ['Daha küçük paketlerin tümü yanıt aldı. Aynı ağda tekrar ölç.','A smaller size got all replies. Repeat on the same network.','На меньший размер пришли все ответы. Повтори в той же сети.','Kiçi ölçegdäki paketleriň ählisine jogap geldi. Şol ulgamda gaýtala.'],
  videoProbeUnstable: ['Yanıtlar tutarsız. Video oynarken tekrar ölç.','Replies varied. Repeat during playback.','Ответы нестабильны. Повтори во время видео.','Jogaplar durnuksyz. Wideo gidýärkä gaýtala.'],
  videoProbeUnknown: ['Paket boyutunu değerlendirmek için yeterli yanıt yok.','Too few replies to assess packet size.','Недостаточно ответов для оценки размера пакетов.','Paket ölçegini kesgitlemek üçin jogap ýeterlik däl.'],
  videoProbeMax: ['Tam yanıt alınan en büyük paket','Largest size with all replies','Макс. размер со всеми ответами','Doly jogap alnan iň uly paket'],
  videoProbeTun: ['Tünel ↓','Tunnel ↓','Туннель ↓','Tunel ↓'],
  videoProbeTcp: ['VPN TCP ↓','VPN TCP ↓','VPN TCP ↓','VPN TCP ↓'],
  videoProbeNote: [
    'Ölçülen boyut yalnız bu teste aittir. Hızlar sunucudan cihaza gönderimi gösterir. TCP kontrol mesajlarını da içerir. Video teslimi doğrulanamaz.',
    'Sizes apply only to this test. Rates show traffic sent towards the device. TCP includes control messages. Video delivery is unverified.',
    'Размеры относятся к этому тесту. Скорость показывает отправку к устройству. TCP включает служебный трафик. Доставка видео не подтверждена.',
    'Ölçegler diňe şu synaga degişli. Tizlik enjama ugradylan traffigi görkezýär. TCP dolandyryş habarlaryny hem öz içine alýar. Wideonyň gowşandygy tassyklanmady.'
  ],
  qualityIssues: ["Kısmi kayıp · Yanıtsız · MTU eksik", "Partial loss · No reply · Incomplete MTU replies", "Частичная потеря · Нет ответа · Неполные ответы MTU", "Bölekleýin ýitgi · Jogapsyz · Doly däl MTU jogaplary"],
  qualityStart: ["Oturumu test et","Test session","Проверить сеанс","Sessiýany barla"],
  qualityClose: ["Kapat","Close","Закрыть","Ýap"],
  qualityBusy: ['Hesap bilgileri güncelleniyor. Ölçümü biraz sonra tekrar deneyin.', 'Account data is being updated. Try measuring again shortly.', 'Данные учётных записей обновляются. Повторите измерение чуть позже.', 'Hasap maglumatlary täzelenýär. Ölçegi biraz soň gaýtalaň.'],
  qualityChanged: ["Oturum değişti veya ölçülemedi. Çevrimiçi listeyi yenile.","Session changed or unavailable. Refresh the online list.","Сеанс изменился или недоступен. Обновите список подключений.","Sessiýa üýtgedi ýa-da elýeterli däl. Sanawy täzeläň."],
  qualityNoReply: ["ICMP yanıtı yok. Cihaz ping’i engelliyor olabilir. Kayıp oranı belirlenemedi.","No ICMP reply. The device may block ping. Loss is unknown.","Нет ответа ICMP. Устройство может блокировать ping. Потери неизвестны.","ICMP jogaby ýok. Enjam ping-i bloklap biler. Ýitgi näbelli."],
  qualityMtuMiss: ["Büyük pakete yanıt yok","No large packet reply","Нет ответа на большой пакет","Uly pakete jogap ýok"],
  qualityPacket: ["Yanıt / gönderilen","Replies / sent","Ответы / отправлено","Jogap / iberilen"],
  qualitySample: ["Ölçülen oturum","Sessions tested","Проверено сеансов","Barlanan sessiýalar"],
  qualityChanges: ["DTLS / TLS dağılımı değişti","DTLS / TLS mix changed","Изменилось соотношение DTLS / TLS","DTLS / TLS paýy üýtgedi"],
  qualityLogs: ["Son {window} kayıtta {count} sanal sunucu UDP uyarısı gruplandı. Bu uyarı tek başına DTLS kesintisi göstermez.","Grouped {count} virtual host UDP warnings in the latest {window} records. This warning alone does not establish a DTLS outage.","В последних {window} записях сгруппировано предупреждений UDP для виртуальных хостов — {count}. Это само по себе не доказывает сбой DTLS.","Soňky {window} ýazgyda wirtual serweriň {count} UDP duýduryşy toparlandy. Diňe şu duýduryş DTLS kesilmesini aňlatmaýar."],
  qualityHistory: ["Bağlantı geçmişi · 24 saat","Connection history · 24 hours","История соединений · 24 часа","Birikme taryhy · 24 sagat"],
  qualityHistoryHint: ["Tüm sunuculardaki manuel oturum ve VPN testlerinin saatlik toplamları. Tekrar ölçülen oturumlar yeniden sayılır.","Hourly totals for manual session and VPN checks across all servers. Repeated samples count again.","Почасовые суммы ручных проверок сеансов и VPN на всех серверах. Повторные замеры учитываются снова.","Ähli serwerlerde el bilen geçirilen sessiýa we VPN synaglarynyň sagatlyk jemi. Gaýtalanan ölçegler täzeden sanalýar."],
  qualityChecks: ["VPN testleri · DNS sorunu","VPN checks · DNS issues","Проверки VPN · Сбои DNS","VPN synaglary · DNS meselesi"],
  qualitySmart: ["Akıllı DNS sadece tünel içinden ölçülebilir.","Smart DNS can only be measured inside the VPN.","Умный DNS можно проверить только внутри VPN.","Akylly DNS diňe VPN içinden ölçelýär."],
  probeRetry: ['Tekrar kontrol ediliyor','Rechecking','Повторная проверка','Täzeden barlanýar'],
  probeNetwork: ['Dış erişim doğrulanamadı','External access unverified','Внешний доступ не подтверждён','Daşarky giriş tassyklanmady'],
  probeDns: ['DNS kaydı doğrulanamadı','DNS record unverified','Не удалось проверить DNS','DNS ýazgysy tassyklanmady'],
  probeTcp: ['TCP 443 yanıt vermedi','No response on TCP 443','Нет ответа на TCP 443','TCP 443 jogap bermedi'],
  probeTls: ['TLS sertifikası doğrulanamadı','TLS certificate unverified','Сертификат TLS не подтверждён','TLS şahadatnamasy tassyklanmady'],
  probeAgain: ['Yeniden kontrol et','Check again','Проверить ещё раз','Täzeden barla'],
  probeReady: ['Tünel yeni müşteri için hazır.','The tunnel is ready for a new customer.','Туннель готов для нового клиента.','Tunel täze müşderi üçin taýýar.'],
  probeHandshake: ['TLS bağlantısı doğrulama tamamlanmadan kesildi','TLS connection interrupted before verification finished','Соединение TLS прервано до завершения проверки','Barlag tamamlanmanka TLS birikmesi kesildi'],
  probeTimeout: [
    'Panelin yeni bağlantılar için yaptığı TLS kontrolü zaman aşımına uğradı. Mevcut oturumlar açık kalabilir.',
    'The panel’s TLS check for new connections timed out. Existing sessions may still be active.',
    'Панель не дождалась ответа при проверке TLS для новых подключений. Текущие сеансы могут продолжать работу.',
    'Panelde täze birikmeleriň TLS barlagy üçin garaşylýan wagt gutardy. Öňki sessiýalar dowam edip biler.'
  ],
  probeTimeoutBadge: ['TLS zaman aşımı','TLS timeout','Тайм-аут TLS','TLS wagty gutardy'],
  probeExternalTimeout: ['Dış TLS kontrolü zaman aşımına uğradı.','The public TLS check timed out.','Время внешней проверки TLS истекло.','Daşarky TLS barlagynyň wagty gutardy.'],
  probeHubOk: ['Ana sunucuda bu alan adının sertifikası doğrulandı.','The main server verified the certificate for this domain locally.','На основном сервере сертификат этого домена прошёл локальную проверку.','Esasy serwerde bu domeniň şahadatnamasy tassyklandy.'],
  probeHubCert: ['Ana sunucuda bu alan adının sertifikası doğrulanamadı.','Local certificate verification failed for this domain on the main server.','На основном сервере сертификат этого домена не прошёл проверку.','Esasy serwerde bu domeniň şahadatnamasy tassyklanmady.'],
  probeHubTcp: ['Ana sunucuda VPN servisine TCP bağlantısı kurulamadı.','The main server could not connect to its VPN service over TCP.','На основном сервере не удалось подключиться к службе VPN по TCP.','Esasy serwerde VPN hyzmatyna TCP arkaly birigip bolmady.'],
  probeHubTimeout: ['Ana sunucudaki yerel kontrol de zaman aşımına uğradı.','The local check on the main server also timed out.','На основном сервере время локальной проверки тоже истекло.','Esasy serwerdäki ýerli barlagyň hem wagty gutardy.'],
  probeHubTls: ['Ana sunucuda yerel TLS bağlantısı kurulamadı.','Local TLS negotiation failed on the main server.','На основном сервере не удалось установить локальное соединение TLS.','Esasy serwerde ýerli TLS birikmesini gurup bolmady.'],
  probeHubTcpTimeout: ['Ana sunucuda VPN servisine TCP bağlantısı zaman aşımına uğradı.', 'The TCP connection to the VPN service timed out on the main server.', 'На основном сервере истекло время подключения к VPN по TCP.', 'Esasy serwerde VPN hyzmatyna TCP arkaly birigmegiň wagty gutardy.'],
  probeHubTlsTimeout: ['Ana sunucuda TCP bağlantısı kuruldu ancak TLS yanıtı zamanında gelmedi.', 'TCP connected on the main server, but the TLS handshake timed out.', 'На основном сервере TCP подключился, но время ожидания TLS истекло.', 'Esasy serwerde TCP birikdi, ýöne TLS jogaby wagtynda gelmedi.'],
  recoverMain: ['Ana VPN servisini yeniden başlat', 'Restart main VPN service', 'Перезапустить основной VPN', 'Esasy VPN hyzmatyny täzeden başlat'],
  recoverWarning: [
    'Ana sunucudaki tüm VPN oturumları kesilebilir. Bu işlem diğer tünellerdeki müşterileri de etkileyebilir.',
    'All VPN sessions on the main server may disconnect, including customers on other tunnels.',
    'Могут прерваться все VPN-сеансы на основном сервере, включая клиентов других туннелей.',
    'Esasy serwerdäki ähli VPN sessiýalary kesilip biler. Bu beýleki tunnellerdäki müşderilere hem täsir edip biler.'
  ],
  recoverConfirm: [
    '{domain} için yerel kontrol tekrarlansın ve gerekirse ana sunucudaki ocserv yeniden başlatılsın mı?',
    'Repeat the local check for {domain} and restart ocserv on the main server if needed?',
    'Повторить локальную проверку для {domain} и при необходимости перезапустить ocserv на основном сервере?',
    '{domain} üçin ýerli barlagy gaýtalap, zerur bolsa esasy serwerde ocserv hyzmatyny täzeden başlatmalymy?'
  ],
  recoverBusy: ['Sunucu meşgul. Yeniden başlatılmadı.', 'Server busy. No restart.', 'Сервер занят. Перезапуска не было.', 'Serwer meşgul. Täzeden başladylmady.'],
  recoverCooldown: ['Yakın zamanda işlem yapıldı. Yeniden başlatılmadı.', 'A recent operation is still in its cooldown period. No restart.', 'После недавней операции нужно подождать. Перезапуска не было.', 'Ýakynda amal geçirildi. Täzeden başladylmady.'],
  recoverUnsafe: ['Güvenli yeniden başlatma koşulları sağlanmadı. Servis değiştirilmedi.', 'Restart conditions were not met. The service was left unchanged.', 'Условия безопасного перезапуска не выполнены. Служба не изменена.', 'Howpsuz başlatmak üçin şertler ýerine ýetmedi. Hyzmat üýtgedilmedi.'],
  recoverHealthy: ['Yerel TLS yanıt verdi. Servis yeniden başlatılmadı.', 'Local TLS responded. No restart was needed.', 'Локальная проверка TLS прошла. Перезапуск не потребовался.', 'Ýerli TLS jogap berdi. Hyzmat täzeden başladylmady.'],
  recoverRestarted: ['Ana VPN servisi yeniden başlatıldı. Yerel TLS doğrulandı.', 'The main VPN service restarted. Local TLS was verified.', 'Основной VPN перезапущен. Локальная проверка TLS прошла.', 'Esasy VPN hyzmaty täzeden başlady. Ýerli TLS tassyklandy.'],
  recoverPublic: ['Dış TLS henüz doğrulanmadı.', 'Public TLS has not been verified yet.', 'Внешняя проверка TLS пока не пройдена.', 'Daşarky TLS entek tassyklanmady.'],
  recoverPending: [
    'Yeniden başlatma istendi. Yerel TLS henüz doğrulanmadı. İşlemi tekrarlama. «Yeniden kontrol et» düğmesini kullan.',
    'Restart requested. Local TLS is unverified. Do not restart again. Use “Check again”.',
    'Перезапуск запрошен. Локальный TLS пока не подтверждён. Не повторяйте перезапуск. Нажмите «Проверить ещё раз».',
    'Täzeden başlatmak soraldy. Ýerli TLS entek tassyklanmady. Amaly gaýtalama. «Täzeden barla» düwmesine bas.'
  ],
  recoverFailed: ['İşlem sonucu doğrulanamadı. Yeniden başlatmayı tekrarlamadan bağlantıyı kontrol et.', 'The outcome could not be confirmed. Check connectivity before retrying a restart.', 'Результат не подтверждён. Проверьте подключение перед новым перезапуском.', 'Netije tassyklanmady. Täzeden başlatmazdan öň birikmäni barla.'],
  probeTimeoutRetry: [
    'Yeni bağlantılar için TLS yeniden kontrol ediliyor.',
    'Rechecking TLS for new connections.',
    'Идёт повторная проверка TLS для новых подключений.',
    'Täze birikmeler üçin TLS täzeden barlanýar.'
  ],
  probeBusy: [
    'Sunucu başka bir kontrol yapıyor. Biraz sonra tekrar dene.',
    'The server is running another check. Try again shortly.',
    'Сервер выполняет другую проверку. Попробуйте чуть позже.',
    'Serwer başga barlag geçirýär. Birazdan gaýtadan synanyş.'
  ],
  probeCooldown: [
    'İki kontrol arasında 5 saniye bekle.',
    'Wait 5 seconds between checks.',
    'Подождите 5 секунд между проверками.',
    'Barlaglaryň arasynda 5 sekunt garaş.'
  ],
  probeExpired: ['TLS sertifikasının süresi doldu','TLS certificate expired','Срок действия сертификата TLS истёк','TLS şahadatnamasynyň möhleti gutardy'],
  probeName: ['TLS sertifikası giriş domainiyle eşleşmiyor','TLS certificate does not match the gateway domain','Сертификат TLS не соответствует домену шлюза','TLS şahadatnamasy giriş domenine gabat gelmeýär'],
  probeBanned: ['VPN servisi ortak giriş IP adresini geçici olarak engelledi','VPN service temporarily blocked the shared gateway IP','Служба VPN временно заблокировала общий IP-адрес шлюза','VPN hyzmaty umumy giriş IP salgysyny wagtlaýyn petikledi'],
  probeConnectionDetail: ['Tekrar dene. Sorun sürerse ana sunucunun VPN servis günlüklerini kontrol et.','Try again. If this continues, check the VPN service logs on the main server.','Повторите попытку. Если сбой повторится, проверьте журнал службы VPN на основном сервере.','Gaýtadan synanyşyň. Mesele dowam etse, esasy serwerdäki VPN hyzmatynyň žurnalyny barlaň.'],
  probeExpiredDetail: ['Ana sunucuda sertifika yenileme sonucunu ve sunucu saatini kontrol et.','Check certificate renewal and the clock on the main server.','Проверьте продление сертификата и время на основном сервере.','Esasy serwerde şahadatnamanyň täzelenendigini we serweriň wagtyny barlaň.'],
  probeNameDetail: ['DNS kaydını ve bu domain için sunulan sertifikayı kontrol et.','Check the DNS record and the certificate served for this domain.','Проверьте запись DNS и сертификат, выдаваемый для этого домена.','DNS ýazgysyny we bu domen üçin hödürlenýän şahadatnamany barlaň.'],
  probeBannedDetail: ['Ana sunucuda başarısız girişleri kontrol et. Engel kalkınca tekrar dene.','Check failed logins on the main server. Try again when the block expires.','Проверьте неудачные попытки входа на основном сервере. Повторите после снятия блокировки.','Esasy serwerde şowsuz girişleri barlaň. Petikleme aýrylanda gaýtadan synanyşyň.'],
  probeCert: ['Sertifika alınamadı','Could not issue certificate','Сертификат не получен','Şahadatnama alynmady'],
  probeInstall: ['Sertifika yüklenemedi','Certificate install failed','Сертификат не установлен','Şahadatnama gurulmady'],
  probeForward: ['Yönlendirme hazır değil','Forwarding is not ready','Маршрутизация не готова','Ýönlendiriş taýýar däl'],
  probePaused: ['Kontrol tamamlanana kadar yeni atama yapılamaz.','New assignments are paused until verification succeeds.','Новые назначения приостановлены до успешной проверки.','Barlag üstünlikli tamamlanýança täze müşderi belläp bolmaýar.'],
  probeDnsDetail: ['Giriş domaininin A kaydını ve kayıtlı VPS adresini kontrol et.','Check the gateway A record and its registered VPS address.','Проверьте A-запись шлюза и адрес VPS в панели.','Giriş domeniniň A ýazgysyny we VPS salgysyny barlaň.'],
  tunnelAccessHint: ['Kişisel kurulum bağlantısını paylaş. Yedek bağlantı için yalnızca müşterinin erişebildiği sunucular kullanılır.','Share the personal setup link. Only servers the customer can access are used for fallback.','Отправьте личную ссылку для настройки. Для резерва используются только разрешённые клиенту серверы.','Şahsy gurnama salgysyny paýlaşyň. Ätiýaçlyk birikme üçin diňe müşderä rugsat berlen serwerler ulanylýar.'],
  tunnelMoveHint: ['Mevcut üyelerin erişimi korunur. Burada seçtiğin yeni üyeler yalnızca bu tünele taşınır. Ek erişim için toplu tünel erişimini kullan.','Existing members keep their access. Customers added here move exclusively to this tunnel. To grant extra access, use bulk tunnel access.','Участники сохранят доступ. Новые клиенты будут переведены только на этот туннель. Дополнительный доступ выдаётся через групповую настройку.','Häzirki agzalaryň rugsatlary saklanar. Täze saýlanan müşderiler diňe şu tunele geçiriler. Goşmaça rugsat üçin köpçülikleýin sazlamany ulanyň.'],
  accessBulk: ['Toplu erişim','Bulk access','Групповой доступ','Toparlaýyn rugsat'],
  serverAdd88: ['Sunucu ekle','Add server','Добавить сервер','Serwer goş'],
  serverKind88: ['Sunucu türü','Server type','Тип сервера','Serwer görnüşi'],
  tunnels86: ['Tüneller','Tunnels','Туннели','Tuneller'],
  noTunnels86: ['Henüz tünel eklenmedi.','No tunnels yet.','Туннелей пока нет.','Entek tunel ýok.'],
  moveTarget86: ['Hedef sunucu','Destination server','Целевой сервер','Maksat serwer'],
  moveTiming90:['Taşıma zamanı','When to move','Когда перенести','Geçiriş wagty'],
  moveWait90:['VPN kapanınca taşı','Wait for VPN disconnect','После отключения VPN','VPN ýapylanda geçir'],
  moveNow90:['Hemen taşı','Move now','Перенести сейчас','Häzir geçir'],
  waitHint90:['Müşteri çevrimdışıysa hemen taşınır. Bağlıysa tüm VPN oturumlarını kapatması beklenir. Kısa kopmalar sayılmaz.',
    'Offline customers move now. Otherwise the move waits until all VPN sessions close. Brief interruptions do not count.',
    'Если клиент не в сети, перенос произойдёт сразу. Иначе дождёмся закрытия всех сеансов VPN. Короткие обрывы не учитываются.',
    'Müşderi birikmedik bolsa, derrew geçiriler. Birigen bolsa, ähli VPN sessiýalaryny ýapmagyna garaşylýar. Gysga arakesmeler hasaba alynmaýar.'],
  moveRisk90:['Yeni seçim önceki izinlerin yerini hemen alır. Müşterinin açık VPN bağlantısı kesilebilir. Yeni sunucuya tekrar bağlanması gerekebilir.',
    'The new selection replaces previous access immediately. This customer may be disconnected and need to reconnect to the new server.',
    'Выбор сразу заменит прежние разрешения. VPN клиента может отключиться. Возможно, потребуется подключиться к новому серверу.',
    'Täze saýlaw öňki rugsatlaryň ýerini derrew alar. Müşderiniň VPN birikmesi kesilip biler. Täze serwere täzeden birikmeli bolup biler.'],
  moveLost90:['Erişimi kaldırılacak açık oturum sayısı {count}.','Active sessions losing access: {count}.',
    'Активных сеансов, которые потеряют доступ: {count}.','Rugsady aýryljak açyk sessiýalaryň sany {count}.'],
  moveSync90:['Node değişikliği bir sonraki eşitlemede uygular.','The node applies the change at its next sync.',
    'Узел применит изменение при следующей синхронизации.','Üýtgeşme indiki sinhronlamada noda geçiriler.'],
  moveOne88: ['Tek node veya tünel','One node or tunnel','Один узел или туннель','Bir nod ýa-da tunel'],
  moveEmpty88: ['Kullanılabilir sunucu yok','No servers available','Нет доступных серверов','Elýeterli serwer ýok'],
  moveAny86: ['Çoklu seçim (node ve tünel)','Multiple nodes and tunnels','Несколько узлов и туннелей','Birnäçe nod we tunel'],
  movePick91: ['En az bir node veya tünel seç.','Select at least one node or tunnel.','Выберите хотя бы один узел или туннель.','Iň azyndan bir nod ýa-da tunel saýlaň.'],
  moveHere86: ['Yalnız bu sunucuya taşı','Move to this server only','Перенести только сюда','Diňe şu serwere geçir'],
  moveHelp86: ['Seçilen sunucular önceki izinlerin yerini alır. Açık oturumlar korunur. Durumu doğrulanamayan hesaplar atlanır.',
    'These servers replace the previous grants. Open sessions stay connected. Accounts with unverified sessions are skipped.',
    'Выбранные серверы заменят текущие разрешения. Активные подключения сохранятся. Аккаунты с непроверенными сеансами пропускаются.',
    'Saýlanan serwerler öňki rugsatlaryň ýerini alar. Açyk birikmeler saklanar. Ýagdaýy tassyklanmadyk hasaplar geçirilmez.'],
  moveImpact86:['Şimdi {move} · Bekleyecek {wait} · Atlanan {skip} · Açık oturum {live}','Now {move} · Pending {wait} · Skipped {skip} · Open sessions {live}',
    'Сразу {move} · В ожидании {wait} · Пропущено {skip} · Сеансов {live}','Häzir {move} · Garaşjak {wait} · Geçirilmejek {skip} · Açyk sessiýa {live}'],
  moved86:['Taşınan {count} · Bekleyen {wait}','Moved {count} · Pending {wait}','Перенесено {count} · В ожидании {wait}','Geçirilen {count} · Garaşýan {wait}'],
  moveCustomer87:['Sunucuya taşı','Move to server','Перенести на сервер','Serwere geçir'],
  movePending87:['Taşıma bekliyor','Move pending','Перенос ожидается','Geçiriş garaşýar'],
  moveCheckOffline:['Çevrimdışı durumu doğrulanıyor.','Confirming the customer is offline.','Проверяем, что клиент отключён.','Müşderiniň ulgamdan çykandygy barlanýar.'],
  moveInventoryWait:['Güncel oturum bilgisi bekleniyor.','Waiting for fresh session data.','Ожидаются свежие данные о сеансах.','Sessiýalar barada täze maglumatlara garaşylýar.'],
  moveTargetWait:['Hedef sunucunun hazır olması bekleniyor.','Waiting for the destination server.','Ожидается готовность целевого сервера.','Saýlanan serweriň taýýar bolmagyna garaşylýar.'],
  moveOnlineWait:['Oturumların kapanması bekleniyor.','Waiting for sessions to end.','Ожидается завершение сеансов.','Sessiýalaryň gutarmagyna garaşylýar.'],
  nodeNoSessionsHere:['Bu node’da oturum yok','No session on this node','На этом узле нет сеансов','Bu nodda sessiýa ýok'],
  nodeListStale:['Liste yenilenemedi. Son bilgiler gösteriliyor.','Refresh failed. Showing the last known list.','Не удалось обновить список. Показаны последние данные.','Sanaw täzelenmedi. Soňky maglumatlar görkezilýär.'],
  moveFilter87:['Taşıma bekleyenler','Pending moves','Ожидающие переноса','Geçirişe garaşýanlar'],
  moveQueue87:['Müşteri tüm VPN oturumlarını kapatınca taşınır. Kısa kopmalarda işlem bekler.',
    'The move waits for all VPN sessions to close. Brief interruptions keep it pending.',
    'Перенос произойдёт после закрытия всех сеансов VPN. При кратких обрывах он останется в ожидании.',
    'Ähli VPN birikmeleri ýapylanda geçiriler. Gysga wagtlyk kesilse, garaşmak dowam eder.'],
  moveCheck87:['Bağlantının kapandığı doğrulanıyor.','Checking that the session has ended.','Проверяем завершение сеанса.','Birikmäniň ýapylandygy barlanýar.'],
  moveUnavailable87:['Bağlantının kapandığı veya hedefin hazır olduğu henüz doğrulanamadı. Node ajanını ve bağlantıyı kontrol et.',
    'Waiting for a confirmed disconnect or a ready destination. Check the node agent and connection.',
    'Ожидается подтверждение отключения или готовности сервера. Проверьте агент узла и соединение.',
    'Birikmäniň ýapylandygy ýa-da serweriň taýýardygy entek tassyklanmady. Nod agentini we birikmäni barlaň.'],
  moveChanged87:['Kayıt değişti. İsteği iptal edip hedefi yeniden seç.','Details changed. Cancel and select the destination again.',
    'Данные изменились. Отмените перенос и выберите сервер заново.','Maglumat üýtgedi. Geçirişi ýatyryp, serweri täzeden saýlaň.'],
  moveCancel87:['Taşımayı iptal et','Cancel move','Отменить перенос','Geçirişi ýatyr'],
  moveAccessEvent87:['Müşterilerin sunucu erişimi kaydedildi.','Customer server access saved.','Доступ клиентов к серверам сохранён.','Müşderileriň serwer rugsatlary ýatda saklandy.'],
  moveRevoke87:['Bekleyen taşıma iptal edilecek.','The pending move will be cancelled.','Ожидающий перенос будет отменён.','Garaşýan geçiriş ýatyrylar.'],
  moveCancelled87:['Bekleyen taşıma iptal edildi.','Pending move cancelled.','Ожидающий перенос отменён.','Garaşýan geçiriş ýatyryldy.'],
  moveCount87:['Şimdi {now} · Bekleyecek {wait}','Now {now} · Pending {wait}','Сразу {now} · В ожидании {wait}','Häzir {now} · Garaşjak {wait}'],
  moveQueued87:['Bekleyen taşıma sayısı {count}.','Pending moves {count}.','Ожидают переноса {count}.','Garaşýan geçirişler {count}.'],
  move_pending:['Bekleyen bir taşıma var. Önce müşterinin bekleyen isteğini iptal et.',
    'There is a pending move. Cancel it from the customer menu first.',
    'Уже есть перенос в ожидании. Сначала отмените его в меню клиента.',
    'Garaşýan geçiriş bar. Ilki müşderi menýusyndan ony ýatyryň.'],
  move_changed:['Taşıma isteği değişti. Listeyi yenile.','The pending move has changed. Refresh the list.',
    'Запрос переноса изменился. Обновите список.','Geçiriş haýyşy üýtgedi. Sanawy täzeläň.'],
  moveUnavailable86:['Oturum doğrulanamadı','Session unverified','Сеанс не проверен','Sessiýa barlanmady'],
  moveSkipped86:['Atlandı','Skipped','Пропущено','Geçirilmedi'],
  moveNoNode86:['Hazır node yok','No ready nodes','Нет готовых узлов','Taýýar nod ýok'],
  generalOn86:['Otomatik geçiş açık','Auto failover on','Автопереход включён','Awtomatiki geçiş açyk'],
  generalOff86:['Otomatik geçiş kapalı','Auto failover off','Автопереход отключён','Awtomatiki geçiş ýapyk'],
  accessExpand: ['Tüm müşterileri göster ({count})','Show all customers ({count})','Показать всех клиентов ({count})','Ähli müşderileri görkez ({count})'],
  accessAction: ['Erişim işlemi','Access action','Действие','Rugsat amaly'],
  accessAdd: ['Tünel erişimi ekle','Grant additional access','Добавить доступ','Goşmaça rugsat ber'],
  accessRemove: ['Tünel erişimini kaldır','Revoke selected access','Отозвать доступ','Saýlanan rugsady aýyr'],
  accessReplace: ['Yalnızca seçilen tüneller','Only selected tunnels','Только выбранные туннели','Diňe saýlanan tuneller'],
  accessSeveral: ['Birden fazla tünel','Multiple tunnels','Несколько туннелей','Birnäçe tunel'],
  accessAll: ['Tüm tüneller (gelecekler dahil)','All tunnels (including future ones)','Все туннели, включая будущие','Ähli tuneller (täzeleri hem)'],
  accessAny: ['Tüm erişim türleri','All access types','Все типы доступа','Ähli rugsat görnüşleri'],
  accessAllHint: ['Mevcut ve gelecekteki tüm doğrulanmış otomatik tünelleri kapsar.','Includes all verified automatic tunnels, now and in the future.','Включает все подтверждённые автоматические туннели, в том числе будущие.','Häzirki we geljekki ähli tassyklanan awtomatik tunelleri öz içine alýar.'],
  accessRemoveHint: ['Son tüneli kaldırmak için genel erişimi seç. Tüm tünellerden çıkarma, erişimi kalan tünellerle sınırlar ve gelecekteki tünelleri kapsamaz.','To remove the last tunnel choose general access. Revoking a tunnel from all-access limits the account to the remaining tunnels and excludes future ones.','Для удаления последнего туннеля выберите общий доступ. При отзыве из всех туннелей останутся только остальные текущие туннели, без будущих.','Soňky tuneli aýyrmak üçin umumy rugsady saýlaň. Ähli tunellerden birini aýyrsaňyz, diňe galan häzirki tuneller saklanar.'],
  accessMoveOnly: ['Bu işlem diğer tünel izinlerini kaldırır.','This removes the other tunnel permissions.','Остальные разрешения будут удалены.','Beýleki tunel rugsatlary aýrylar.'],
  accessPick: ['En az bir tünel seç.','Select at least one tunnel.','Выберите хотя бы один туннель.','Iň azyndan bir tunel saýlaň.'],
  accessLast: ['Son tünel kaldırılamaz. Genel VPN erişimini açıkça seç.','To remove the last tunnel, explicitly select general VPN access.','Для удаления последнего туннеля выберите общий доступ к VPN.','Soňky tuneli aýyrmak üçin umumy VPN rugsadyny saýlaň.'],
  accessPickMember: ['En az bir müşteri seç.','Select at least one customer.','Выберите хотя бы одного клиента.','Iň azyndan bir müşderi saýlaň.'],
  accessSelected: ['Seçilen müşteri · {count}','Selected customers · {count}','Выбрано клиентов · {count}','Saýlanan müşderiler · {count}'],
  accessImpact: ['{count} müşteri değişecek · {sessions} oturum kesilebilir','{count} customers affected · {sessions} sessions may disconnect','Изменения для {count} клиентов · Возможные отключения · {sessions}','{count} müşderi üýtgär · {sessions} birikme kesilip biler'],
  accessNoChanges: ['Seçilen müşterilerin erişimi değişmiyor.','The selected customers already have this access.','Доступ выбранных клиентов не изменится.','Saýlanan müşderileriň rugsady üýtgemeýär.'],
  confirmAction: ['Bu işlemi onaylıyor musun?','Confirm this action?','Подтвердить действие?','Bu amaly tassyklaýarsyňyzmy?'],
  approveAction: ['Onaylıyorum','Confirm','Подтверждаю','Tassyklaýaryn'],
  tunnel_manage_first: ['Kalan tünellerde önce müşteri atamasını etkinleştir veya yalnızca kısıtlı tünelleri seç.','Enable customer assignment on the remaining tunnels first or select only restricted tunnels.','Сначала включите назначение клиентов для оставшихся туннелей или выберите только ограниченные.','Ilki galan tunellerde müşderi bellemegi açyň ýa-da diňe çäklendirilen tunelleri saýlaň.'],
  tunnelAll: ['Tüm tüneller','All tunnels','Все туннели','Ähli tuneller'],
  tunnelCount: ['{count} müşteri','{count} customers','Клиентов · {count}','{count} müşderi'],
  tunnelTransfer: ['Tünel değişikliği','Tunnel change','Смена туннеля','Tunel çalşygy'],
  tunnelCurrent: ['Şu anki tünel','Current tunnel','Текущий туннель','Häzirki tunel'],
  tunnelSelectShown: ['Sonuçları seç','Select matches','Выбрать все результаты','Netijeleri saýla'],
  tunnelClear: ['Seçimi temizle','Clear selection','Очистить выбор','Saýlawy aýyr'],
  tunnelPreview: ['Taşınacaklar · {count}','Moving · {count}','К переносу · {count}','Geçiriljekler · {count}'],
  tunnelChoose: ['VPN sunucusu seç','Select a VPN server','Выберите VPN-сервер','VPN serwerini saýlaň'],
  tunnelNotManaged: ['Atama kapalı','Assignments off','Назначение отключено','Bellemek öçürilen'],
  tunnelNewDefault: ['Yeni müşteriler için varsayılan yap','Make default for new customers','По умолчанию для новых клиентов','Täze müşderiler üçin esasy tunel et'],
  tunnelDefault: ['Yeni müşteriler için varsayılan','Default for new customers','По умолчанию для новых клиентов','Täze müşderiler üçin esasy'],
  tunnelProtect: ['Müşteri ata','Assign','Назначить','Müşderi belle'],
  tunnelManage: ['Yönet','Manage','Настроить','Dolandyr'],
  tunnelUnprotect: ['Tünel kısıtlamasını kaldır','Remove tunnel restriction','Снять ограничение туннеля','Tunel çäklendirmesini aýyr'],
  tunnelReleased: ['Genel VPN erişimi','General VPN access','Общий доступ к VPN','Umumy VPN elýeterliligi'],
  tunnelRestricted: ['Yalnız atananlar','Assigned only','Только назначенные','Diňe bellenenler'],
  tunnelProtectWarning: ['Bu tüneli yalnızca seçtiğim hesaplara açıyorum. Seçmediğim müşteriler bu tünelden tekrar bağlanamaz.','I am restricting this tunnel to the selected accounts. Other customers will no longer be able to connect through it.','Этот туннель будет доступен только выбранным клиентам. Остальные не смогут подключиться через него снова.','Bu tuneli diňe saýlan hasaplaryma açýaryn. Beýleki müşderiler bu tunel arkaly gaýtadan birigip bilmezler.'],
  tunnelOpenWarning: ['Bu tünel genel VPN erişimi olan müşterilere açılacak.','This tunnel will open to customers with general VPN access.','Туннель станет доступен клиентам с общим доступом к VPN.','Bu tunel umumy VPN elýeterliligi bolan müşderilere açylar.'],
  tunnelReconnect: ['Yedek bağlantıda yalnızca izin verilen sunucular kullanılır. Erişimi kaldırılan oturumlar kesilebilir. Gerekirse profili kişisel bağlantıdan tekrar içe aktar.','Fallback uses only permitted servers. Sessions that lose access may disconnect. If needed, reimport the profile from the personal link.','Резервное подключение использует только разрешённые серверы. Сеансы с отозванным доступом могут прерваться. При необходимости импортируйте профиль заново по личной ссылке.','Ätiýaçlyk birikme diňe rugsat berlen serwerleri ulanýar. Rugsady aýrylan birikmeler kesilip biler. Gerek bolsa, şahsy salgydan profili gaýtadan goşuň.'],
  tunnelReleaseWarning: ['Hesabı tünelden çıkarıp genel VPN erişimini açıyorum.','I am unassigning this account and restoring general VPN access.','Я отвязываю эту учётную запись и возвращаю ей общий доступ к VPN.','Hasaby tunelden aýryp, umumy VPN elýeterliligini açýaryn.'],
  tunnelListSaved: ['Tünel müşteri listesi güncellendi','Tunnel customer list updated','Список клиентов туннеля обновлён','Tuneliň müşderi sanawy täzelendi'],
  tunnelMoved: ['Müşterinin VPN tüneli değiştirildi','Customer tunnel updated','Туннель клиента изменён','Müşderiniň VPN tuneli üýtgedildi'],
  tunnelSessionsPending: ['Tünel ataması kaydedildi. Önceki oturumların kapandığı henüz doğrulanamadı.','Tunnel assignment saved. Closure of previous sessions has not yet been confirmed.','Назначение туннеля сохранено. Завершение прежних сеансов пока не подтверждено.','Tunel belligi ýatda saklandy. Öňki sessiýalaryň ýapylandygy entek tassyklanmady.'],
  tunnel_changed: ['Liste değişti. Pencereyi kapatıp yenile ve tekrar dene.','The list changed. Close, refresh and try again.','Список изменился. Закройте окно, обновите список и повторите.','Sanaw üýtgedi. Penjiräni ýapyp, sanawy täzeläň we gaýtadan synanyşyň.'],
  tunnel_unavailable: ['Tünel henüz hazır değil.','Tunnel is not ready yet.','Туннель ещё не готов.','Tunel entek taýýar däl.'],
  tunnel_in_use: ['Tünel hâlâ kullanımda. Atamaları kontrol et.','This tunnel is still in use. Check assignments.','Туннель используется. Проверьте назначения.','Tunel heniz ulanylýar. Bellikleri barla.'],
  tunnel_required: ['Yeni müşteri için bir tünel seç.','Select a tunnel for the new customer.','Выберите туннель для нового клиента.','Täze müşderi üçin tunel saýlaň.'],
  tunnel_hook: ['VPN giriş denetimi etkin değil. Ana sunucunun bağlantı ayarlarını kontrol et.','VPN admission checks are off. Check the main server configuration.','Проверка входа VPN отключена. Проверьте настройки основного сервера.','VPN giriş barlagy işjeň däl. Esasy serweriň sazlamalaryny barlaň.'],
  tunnel_update_nodes: ['Önce eski VPN node’larını güncelle ve eşitle.','Update and sync the older VPN nodes first.','Сначала обновите и синхронизируйте устаревшие VPN-узлы.','Ilki köne VPN düwünlerini täzeläň we sinhronlaň.'],
  tunnel_invalid: ['Tünel ve müşteri seçimini kontrol et.','Check the tunnel and customer selection.','Проверьте выбор туннеля и клиентов.','Tunel we müşderi saýlawyňyzy barlaň.'],
  tunnel_sessions: ['Açık bağlantılar doğrulanamadı. Listeyi yenileyip tekrar dene.','Active sessions could not be verified. Refresh and retry.','Не удалось проверить активные сеансы. Обновите список и повторите.','Açyk birikmeleri barlap bolmady. Sanawy täzeläp gaýtadan synanyşyň.'],
  nodeUsageUnreadable: ['Kayıtlı trafik doğrulanamadı. Sunucu kaldırılmadı. Trafik kaydını kontrol edip tekrar dene.', 'Saved traffic could not be verified. The server was kept. Check the traffic file and try again.', 'Не удалось проверить сохранённый трафик. Сервер не удалён. Проверьте файл трафика и повторите попытку.', 'Saklanan trafik barlanyp bilinmedi. Serwer aýrylmady. Trafik faýlyny barlap, gaýtadan synanyşyň.'],
  nodeUsagePending: ['Node trafik eşitlemesi bekleniyor. Eski bir sürüm kullanıyorsan node’u güncelle.', 'Waiting for node traffic to sync. Update the node if it runs an older version.', 'Ожидание синхронизации трафика узла. Обновите узел, если используется старая версия.', 'Node traffiginiň deňleşdirilmegine garaşylýar. Köne wersiýa ulanylýan bolsa, node serwerini täzeläň.'],
  gatewayRename: ['Gateway domainini değiştir', 'Change gateway domain', 'Сменить домен шлюза', 'Gateway domenini üýtget'],
  gatewayRenameHint: ['Yeni domaini önce aynı gateway IP adresine yönlendir. DNS ve TLS doğrulanana kadar mevcut adres yayımlanır. Sertifika kurulumu VPN bağlantılarını kesebilir.', 'Point the new domain to the same gateway IP first. The current address stays published until DNS and TLS pass. Certificate installation may interrupt VPN sessions.', 'Сначала направьте новый домен на тот же IP шлюза. До проверки DNS и TLS сохраняется прежний адрес. Установка сертификата может прервать VPN-сеансы.', 'Täze domeni ilki şol gateway IP salgysyna ugrukdyryň. DNS we TLS barlanýança öňki salgy ulanylýar. Sertifikat gurnalan wagty VPN birikmeleri kesilip biler.'],
  gatewayUndo: ['Değişikliği iptal et', 'Cancel domain change', 'Отменить смену домена', 'Domen çalşygyny ýatyr'],
  gatewayUndoHint: ['{name} kullanılmaya devam edilsin mi?', 'Keep using {name}?', 'Продолжить использовать {name}?', '{name} ulanylmagyny dowam etmelimi?'],
  missingPasswordHint: ['Bu hesabı açmadan önce Şifre menüsünden yeni bir VPN şifresi belirle.', 'Set a VPN password from the Password menu before enabling this account.', 'Задайте пароль VPN в меню «Пароль» перед включением аккаунта.', 'Hasaby işe girizmezden öň Parol bölüminde täze VPN parolyny belläň.'],
  customerPages: ['Müşteri sayfaları', 'Customer pages', 'Страницы клиентов', 'Müşderi sahypalary'],
  updateProgress: ['Güncelleme ilerlemesi', 'Update progress', 'Ход обновления', 'Täzelenmäniň gidişi'],
  bin81Notice: ['Yalnızca hesap ayarları geri dönüşüm kutusuna taşınır. Parola saklanmaz.', 'Only account settings go to the recycle bin. The password is discarded.', 'В корзине сохраняются только настройки аккаунта. Пароль удаляется.', 'Sebetde diňe hasabyň sazlamalary saklanýar. Parol pozulýar.'],
  deleteConsequences: ['Profil bağlantısı geçersiz olacak. Cihaz ve trafik kayıtları silinecek.', 'The profile link will stop working. Device and traffic records will be erased.', 'Ссылка на профиль перестанет действовать. История устройств и трафика будет удалена.', 'Profil baglanyşygy güýjüni ýitirer. Enjam we trafik ýazgylary pozular.'],
  deleteRefresh: ['Hesap doğrulanamadı. Müşteri listesini yenileyip tekrar dene.', 'Could not verify the account. Refresh the customer list and try again.', 'Не удалось проверить аккаунт. Обновите список клиентов и повторите попытку.', 'Hasaby barlap bolmady. Müşderileriň sanawyny täzeläp, gaýtadan synanyşyň.'],
  sessionIndex: ['Oturum {n}', 'Session {n}', 'Сеанс {n}', '{n}-nji sessiýa'],
  customerFilter: ['Müşterileri filtrele','Filter customers','Фильтр клиентов','Müşderileri süz'],
  expiryToday: ['Bugün bitecekler','Expiring today','Истекают сегодня','Şu gün möhleti dolýanlar'],
  expiryThree: ['3 gün içinde bitecekler','Expiring within 3 days','Истекают за 3 дня','3 günüň içinde möhleti dolýanlar'],
  expirySeven: ['7 gün içinde bitecekler','Expiring within 7 days','Истекают за 7 дней','7 günüň içinde möhleti dolýanlar'],
  renewMonth: ['+30 gün uzat','Extend by 30 days','Продлить на 30 дней','30 gün uzalt'],
  extendDays: ['Gün ekle','Add days','Добавить дни','Gün goş'],
  daysFromNow: ['Bugünden itibaren gün belirle','Set days from now','Задать срок с сегодняшнего дня','Şu günden başlap möhlet belle'],
  currentExpiry: ['Mevcut bitiş','Current expiry','Текущий срок','Häzirki möhlet'],
  newExpiry: ['Yeni bitiş','New expiry','Новый срок','Täze möhlet'],
  extendActiveHint: ['Günler mevcut bitişe eklenir. Kalan süre korunur.','Days are added to the current expiry, keeping the remaining time.','Дни добавятся к текущему сроку. Остаток сохранится.','Günler häzirki möhletiň üstüne goşular. Galan wagt saklanar.'],
  extendExpiredHint: ['Süre dolduğu için yeni süre kaydettiğinde başlar.','The subscription has expired. The new term begins when you save.','Срок истёк. Новый срок начнётся при сохранении.','Möhlet doldy. Täze möhlet ýatda saklanyňyzda başlar.'],
  replaceDaysHint: ['Yeni süre bugünden başlar ve kalan sürenin yerini alır.','The new term starts now and replaces any time left.','Новый срок начнётся сейчас и заменит оставшееся время.','Täze möhlet şu günden başlap, galan wagtyň ýerini tutar.'],
  unlimitedDaysHint: ['Bu hesap süresiz. Gün eklemek için önce bir bitiş tarihi belirle.','This account has no expiry. Set an expiry before adding days.','Срок не ограничен. Чтобы добавлять дни, сначала задайте срок.','Bu hasabyň möhleti çäksiz. Gün goşmak üçin ilki gutarýan senesini belläň.'],
  disabledExpiryHint: ['Hesap durdurulmuş olarak kalır.','The account will remain disabled.','Аккаунт останется отключённым.','Hasap ýapyk galar.'],
  expiryChanged: ['Süre değişti. Listeyi yenileyip müşteriyi tekrar seç.','The expiry changed. Refresh the list and select the customer again.','Срок изменился. Обновите список и снова выберите клиента.','Möhlet üýtgedi. Sanawy täzeläp, müşderini gaýtadan saýlaň.'],
  expiryRange: ['Yeni bitiş bugünden sonraki 3.650 gün içinde olmalı.','The new expiry must be within the next 3,650 days.','Дата окончания должна быть в пределах следующих 3650 дней.','Täze möhlet indiki 3650 günüň içinde bolmaly.'],
  gatewayTraffic: ['Gateway trafiğini ölç','Measure gateway traffic','Измерить трафик шлюза','Şlýuzyň traffigini ölçe'],
  trafficWaiting: ['Gateway raporları bekleniyor. Bu giriş üzerinden VPN kullanırken ölçüm yapabilirsin.','Waiting for gateway reports. Use the VPN through this gateway during measurement.','Ожидание отчётов. Во время замера используйте VPN через этот шлюз.','Şlýuzyň hasabatlaryna garaşylýar. Ölçeg wagtynda şu şlýuz arkaly VPN ulanyň.'],
  trafficMissing: ['Karşılaştırılabilir iki güncel sayaç raporu alınamadı.','Two comparable recent counter samples are unavailable.','Нет двух сопоставимых свежих отчётов.','Deňeşdirmek üçin iki sany täze hasabat ýok.'],
  trafficWindow: ['{seconds} saniyelik ölçüm · İstemciden hub’a / hub’dan istemciye','{seconds}-second sample · Client to hub / hub to client','Замер за {seconds} с · От клиента к хабу / от хаба к клиенту','{seconds} sekuntlyk ölçeg · Müşderiden haba / habdan müşderä'],
  flowBoth: ['İki yönde trafik var','Traffic in both directions','Трафик в обе стороны','Iki tarapa hem traffik bar'],
  flowInbound: ['Yalnızca hub’a doğru trafik var','Traffic only toward hub','Трафик только к хабу','Diňe haba tarap traffik bar'],
  flowOutbound: ['Yalnızca istemciye doğru trafik var','Traffic only toward client','Трафик только к клиенту','Diňe müşderä tarap traffik bar'],
  flowIdle: ['Trafik görülmedi','No traffic observed','Трафик не наблюдался','Traffik görünmedi'],
  dnsNote: ['DNS değişikliği yeni VPN oturumlarında uygulanır.', 'DNS changes apply to new VPN sessions.', 'Настройки DNS применяются к новым VPN-сеансам.', 'DNS üýtgeşmeleri täze VPN sessiýalarynda ulanylýar.'],
  roamingAllowed: ['Ağ değişiminde oturum devamı', 'Session roaming', 'Сохранение сеанса при смене сети', 'Tor üýtgände sessiýany dowam etdirmek'],
  sessionTimeoutsDisabled: ['Sunucu oturum süre sınırı kapalı', 'Server session time limits disabled', 'Ограничения времени сеанса отключены', 'Serweriň sessiýa wagt çäkleri öçürilen'],
  reconnectWindow: ['Yeniden bağlanma süresi (sn)', 'Reconnect window (seconds)', 'Окно переподключения (сек.)', 'Täzeden birikmek üçin wagt (sek.)'],
  ocservActive: ['ocserv çalışıyor', 'ocserv running', 'ocserv работает', 'ocserv işleýär'],
  ocservQueue: ['En dolu TCP kuyruğu · bekleyen / kapasite', 'Busiest TCP queue · pending / capacity', 'Самая загруженная очередь TCP · ожидание / ёмкость', 'Iň köp işleýän TCP nobaty · garaşýan / sygym'],
  ocservTasks: ['ocserv görev sayısı / sınır', 'ocserv tasks / limit', 'Задачи ocserv / лимит', 'ocserv işleriniň sany / çäk'],
  ocservFiles: ['Açık dosya / sınır', 'Open files / limit', 'Открытые файлы / лимит', 'Açyk faýllar / çäk'],
  ocservClients: ['Ana sunucu · bağlı oturumlar', 'Main server · connected sessions', 'Основной сервер · активные сеансы', 'Esasy serwer · birikdirilen sessiýalar'],
  ocservOtherStates: ['Ana sunucu · diğer oturumlar', 'Main server · other session states', 'Основной сервер · прочие сеансы', 'Esasy serwer · beýleki sessiýalar'],
  ocservMaxClients: ['Ayarlardaki bağlantı sınırı', 'Configured client limit', 'Лимит клиентов в настройках', 'Sazlamalardaky birikme çägi'],
  raiseCapacity: ['Bağlantı sınırını 64’e çıkar', 'Raise connection limit to 64', 'Увеличить лимит подключений до 64', 'Birikme çägini 64-e ýetir'],
  raiseCapacity100: ['Bağlantı sınırını 100’e çıkar', 'Raise connection limit to 100', 'Увеличить лимит подключений до 100', 'Birikme çägini 100-e ýetir'],
  capacityConfirm: [
    'Ana sunucuda tüm tünellerin paylaştığı bağlantı sınırı değişecek. Mevcut sınır {before}, yeni sınır {after}. Kaynak kullanımı artabilir. Müşteri başına cihaz sınırları korunur. Panel ayarları yedekler ve VPN servisini yeniden başlatmadan SIGHUP ile yapılandırmayı yeniden okutur.',
    'Raise the main server’s shared connection limit for all tunnels from {before} to {after}? Resource use may increase. Each customer keeps their device limit. The panel backs up the configuration and reloads it with SIGHUP without restarting the VPN service.',
    'Увеличить общий лимит подключений всех туннелей на основном сервере с {before} до {after}? Нагрузка может вырасти. Лимиты устройств клиентов сохранятся. Панель создаст резервную копию настроек и применит их по SIGHUP без перезапуска VPN.',
    'Esasy serwerde ähli tuneller üçin umumy birikme çägi üýtgär. Häzirki çäk {before}, täze çäk {after}. Serweriň ýüküniň artmagy mümkin. Müşderileriň enjam çäkleri üýtgemez. Panel sazlamalaryň ätiýaçlyk nusgasyny alar we VPN hyzmatyny täzeden başlatman SIGHUP arkaly sazlamalary täzeden okadar.'
  ],
  capacitySaved: ['Sınır {after} olarak kaydedildi. VPN servisine yeniden okuma isteği gönderildi.', 'Limit saved as {after}. The VPN service was asked to reload.', 'Лимит {after} сохранён. Службе VPN отправлен запрос на обновление настроек.', 'Çäk {after} hökmünde ýatda saklandy. VPN hyzmatyna sazlamalary täzeden okamak haýyşy iberildi.'],
  capacity_changed: ['Ayar değişti. Bağlantıyı tekrar test et.', 'Settings changed. Test the connection again.', 'Настройки изменились. Повторите проверку.', 'Sazlama üýtgedi. Birikmäni gaýtadan barlaň.'],
  capacity_busy: ['Sunucu meşgul. Biraz sonra tekrar test et.', 'Server busy. Test again shortly.', 'Сервер занят. Повторите проверку позже.', 'Serwer meşgul. Biraz soň gaýtadan barlaň.'],
  capacity_failed: ['Değişiklik doğrulanamadı. Tekrar denemeden önce bağlantıyı test et.', 'Change unconfirmed. Test the connection before retrying.', 'Изменение не подтверждено. Перед повтором проверьте подключение.', 'Üýtgeşme tassyklanmady. Gaýtalamazdan öň birikmäni barlaň.'],
  capacity_rollback_failed: ['Geri alma doğrulanamadı. Ana sunucudaki VPN ayarlarını kontrol et.', 'Rollback unconfirmed. Check the VPN configuration on the main server.', 'Откат не подтверждён. Проверьте конфигурацию VPN на основном сервере.', 'Öňki sazlamalaryň dikeldilendigi tassyklanmady. Esasy serwerdäki VPN sazlamalaryny barlaň.'],
  ocservRate: ['Ayarlardaki bağlantı aralığı (ms)', 'Configured connection interval (ms)', 'Интервал подключений в настройках (мс)', 'Birikme aralygy (ms)'],
  ocservAuthTimeout: ['Kimlik doğrulama süresi (sn)', 'Authentication timeout (s)', 'Тайм-аут авторизации (с)', 'Şahsyýeti barlamak möhleti (sek.)'],
  ocservLimitLog: ['Son bağlantı sınırı uyarısı', 'Last client limit warning', 'Последнее сообщение о лимите клиентов', 'Birikme çägi barada soňky duýduryş'],
  ocservFilesLog: ['Son dosya sınırı uyarısı', 'Last file limit warning', 'Последнее сообщение о лимите файлов', 'Faýl çägi barada soňky duýduryş'],
  ocservForkLog: ['Son işlem veya bellek hatası', 'Last process or memory error', 'Последняя ошибка процесса или памяти', 'Iň soňky amal ýa-da ýat ýalňyşlygy'],
  gatewayProbeMs: ['Dış TCP ve TLS testi', 'External TCP and TLS test', 'Внешняя проверка TCP и TLS', 'Daşarky TCP we TLS barlagy'],
  gatewayProbeCount: ['Bağlantı denemesi sayısı', 'Connection attempts', 'Попыток подключения', 'Birikmek synanyşyklarynyň sany'],
  ocservRestarts: ['Otomatik ocserv yeniden başlatmaları', 'Automatic ocserv restarts', 'Автоматические перезапуски ocserv', 'ocserv-iň awtomatik gaýtadan başladylyşy'],
  udpForwarding: ['Yerel UDP yönlendirme ve NAT', 'Local UDP forwarding and NAT', 'Локальная пересылка UDP и NAT', 'Ýerli UDP ugradyş we NAT'],
  udpFirewall: ['UFW izin kuralı · UDP', 'UFW allow rule · UDP', 'Разрешающее правило UFW · UDP', 'UFW rugsat düzgüni · UDP'],
  udpRuleFound: ['Bulundu', 'Detected', 'Найдено', 'Tapyldy'],
  udpRuleMissing: ['Tespit edilmedi', 'Not detected', 'Не обнаружено', 'Tapylmady'],
  detailedSpeedTest: ["WireGuard hız testi","WireGuard speed test","Тест скорости WireGuard","WireGuard tizlik synagy"],
  speedHint: ["WireGuard hattı · Test hedefi TCP 75, UDP 35 Mbps. Telefon hızını ölçmez.","WireGuard link · Test targets TCP 75, UDP 35 Mbps. Excludes the phone link.","Канал WireGuard · Цели теста TCP 75, UDP 35 Мбит/с. Без участка до телефона.","WireGuard ugry · Synag maksady TCP 75, UDP 35 Mbps. Telefonyň tizligini ölçemeýär."],
  speedUntested: ['Test edilmedi', 'Not tested', 'Тест не проводился', 'Barlanmady'],
  sessionRefreshed: ['Oturum sayfası yenileniyor. İşlemi tekrar deneyin.', 'Refreshing the session page. Try the action again.', 'Страница сеанса обновляется. Повторите действие.', 'Sessiýa sahypasy täzelenýär. Amaly täzeden synanyşyň.'],
  speedQueued: ['Ağ geçidi bekleniyor…', 'Waiting for the gateway…', 'Ожидание шлюза…', 'Şlýuza garaşylýar…'],
  speedRunning: ['WireGuard hattı ölçülüyor…', 'Measuring the WireGuard link…', 'Измерение канала WireGuard…', 'WireGuard kanaly ölçenýär…'],
  speedComplete: ['Hız testi tamamlandı', 'Speed test complete', 'Тест скорости завершён', 'Tizlik synagy tamamlandy'],
  speedFailed: ['Hız testi tamamlanamadı', 'Speed test did not complete', 'Тест скорости не завершён', 'Tizlik synagy tamamlanmady'],
  speedLastSuccess: ['Son başarılı ölçüm', 'Last completed measurement', 'Последнее успешное измерение', 'Soňky üstünlikli ölçeg'],
  gatewayReport: ['Son gateway raporu', 'Last gateway report', 'Последний отчёт шлюза', 'Şlýuzyň soňky hasabaty'],
  gatewayRoute: ['Gateway rotası', 'Gateway route', 'Маршрут шлюза', 'Şlýuzyň ugry'],
  gatewayNat: ['Gateway NAT kuralları', 'Gateway NAT rules', 'Правила NAT шлюза', 'Şlýuzyň NAT düzgünleri'],
  hubReturnRoute: ['Ana VPS dönüş rotası', 'Hub return route', 'Обратный маршрут сервера', 'Esasy VPS-iň yzyna ugry'],
  legacyInterface: ['Ana VPS’te eski WireGuard arayüzü', 'Older WireGuard interface on hub', 'Старый интерфейс WireGuard на сервере', 'Esasy VPS-de öňki WireGuard interfeýsi'],
  interfacePresent: ['Var', 'Present', 'Есть', 'Bar'],
  interfaceAbsent: ['Yok', 'Absent', 'Нет', 'Ýok'],
  wgHandshake: ['Son WireGuard el sıkışması', 'Last WireGuard handshake', 'Последнее рукопожатие WireGuard', 'WireGuard-yň soňky baglanyşygy'],
  wgTransfer: ['WireGuard aktarımı (alınan / gönderilen)', 'WireGuard transfer (received / sent)', 'Трафик WireGuard (приём / передача)', 'WireGuard traffigi (kabul / iberiş)'],
  gatewayResources: ['Gateway CPU / RAM', 'Gateway CPU / RAM', 'ЦП / ОЗУ шлюза', 'Şlýuzyň CPU / RAM ulanyşy'],
  gatewayErrors: ['Arayüz hataları (alınan / gönderilen)', 'Interface errors (RX / TX)', 'Ошибки интерфейса (RX / TX)', 'Interfeýs ýalňyşlary (RX / TX)'],
  gatewayDrops: ['Düşen arayüz paketleri (alınan / gönderilen)', 'Interface drops (RX / TX)', 'Потери интерфейса (RX / TX)', 'Interfeýsde ýiten paketler (RX / TX)'],
  liveTcp: ['443/TCP son örnek (giriş / çıkış)', '443/TCP last sample (ingress / egress)', '443/TCP последний замер (вход / выход)', '443/TCP soňky ölçeg (giriş / çykyş)'],
  liveUdp: ['443/UDP son örnek (giriş / çıkış)', '443/UDP last sample (ingress / egress)', '443/UDP последний замер (вход / выход)', '443/UDP soňky ölçeg (giriş / çykyş)'],
  activeTransports: ['Oturumlar (DTLS / TLS)', 'Sessions (DTLS / TLS)', 'Сеансы (DTLS / TLS)', 'Sessiýalar (DTLS / TLS)'],
  mtuTarget: ['Hedef ocserv MTU', 'Target ocserv MTU', 'Целевой MTU ocserv', 'Maksatlaýyn ocserv MTU'],
  mtuConfig: ['Yapılandırma MTU', 'Configured MTU', 'Настроенный MTU', 'Sazlanan MTU'],
  mtuActive: ['Aktif VPN arayüzleri MTU', 'Active VPN interface MTUs', 'MTU активных интерфейсов VPN', 'Işjeň VPN interfeýsleriniň MTU-sy'],
  mtuFit: ['MTU uyumu', 'MTU compatibility', 'Совместимость MTU', 'MTU laýyklygy'],
  speedTcpUp: ['TCP · Gateway → Ana VPS', 'TCP · Gateway → Hub', 'TCP · Шлюз → Сервер', 'TCP · Şlýuz → Esasy VPS'],
  speedTcpDown: ['TCP · Ana VPS → Gateway', 'TCP · Hub → Gateway', 'TCP · Сервер → Шлюз', 'TCP · Esasy VPS → Şlýuz'],
  speedUdpUp: ['UDP · Gateway → Ana VPS', 'UDP · Gateway → Hub', 'UDP · Шлюз → Сервер', 'UDP · Şlýuz → Esasy VPS'],
  speedUdpDown: ['UDP · Ana VPS → Gateway', 'UDP · Hub → Gateway', 'UDP · Сервер → Шлюз', 'UDP · Esasy VPS → Şlýuz'],
  speedPing: ['WireGuard ping', 'WireGuard ping', 'Пинг WireGuard', 'WireGuard ping'],
  speedLoadedPing: ['İndirme yükü altında ping', 'Ping during download', 'Пинг при загрузке', 'Ýüklenende ping'],
  speedLoss: ['kayıp', 'loss', 'потерь', 'ýitgi'],
  speedRetries: ['yeniden iletim', 'retransmissions', 'повторных передач', 'gaýtadan iberiş'],
  dnsPresets: ['Yedek DNS’leri ekle', 'Add backup DNS', 'Добавить резервные DNS', 'Ätiýaçlyk DNS goş'],
  dnsTest: ['DNS adreslerini test et', 'Test DNS resolvers', 'Проверить DNS', 'DNS salgylaryny barla'],
  dnsResponds: ['yanıt veriyor', 'responds', 'отвечает', 'jogap berýär'],
  bbrUnsupported: ['Desteklenmiyor', 'Unsupported', 'Не поддерживается', 'Goldanylmaýar'],
  smartDnsTitle: ['Platform / alan adına göre akıllı DNS', 'Platform/domain smart DNS', 'Умный DNS по домену/платформе', 'Platforma/domen boýunça akylly DNS'],
  smartDnsHint: ['Her satır JSON kuralı: domainleri ve upstream IP/HTTPS DoH adresini gir. Diğer domainler varsayılan DNS’i kullanır.', 'Use JSON rules with domains and an IP or HTTPS DoH upstream. Other domains use the default DNS.', 'Правило JSON: домены и IP или HTTPS DoH. Остальные домены используют DNS по умолчанию.', 'JSON düzgüninde domenleri we IP ýa-da HTTPS DoH upstream giriziň. Galanlary esasy DNS-i ulanýar.'],
  dnsFallbackLabel: ['Varsayılan DNS / DoH', 'Default DNS / DoH', 'DNS / DoH по умолчанию', 'Esasy DNS / DoH'],
  dnsRulesLabel: ['Kurallar (JSON listesi)', 'Rules (JSON list)', 'Правила (список JSON)', 'Düzgünler (JSON sanawy)'],
  saveSmartDns: ['Akıllı DNS’i etkinleştir ve kaydet', 'Enable and save smart DNS', 'Включить и сохранить умный DNS', 'Akylly DNS-i aç we sakla'],
  disableSmartDns: ['Akıllı DNS’i kapat', 'Disable smart DNS', 'Отключить умный DNS', 'Akylly DNS-i öçür'],
  smartDnsEnabled: ['Akıllı DNS etkin', 'Smart DNS enabled', 'Умный DNS включён', 'Akylly DNS açyk'],
  smartDnsDisabled: ['Akıllı DNS kapalı', 'Smart DNS disabled', 'Умный DNS выключен', 'Akylly DNS öçük'],
  smartDnsSaved: ['Platform bazlı DNS kuralları kaydedildi.', 'Platform DNS rules saved.', 'Правила DNS сохранены.', 'Platform DNS düzgünleri saklandy.'],
  dnsRulesInvalid: ['DNS kurallarının JSON biçimini kontrol et.', 'Check the DNS rules JSON.', 'Проверьте JSON правил DNS.', 'DNS düzgünleriniň JSON görnüşini barlaň.'],
  telegramBackupTitle: ['Yedekler ve VPS taşıma', 'Backups and VPS migration', 'Копии и перенос на VPS', 'Nusgalar we VPS-e göçürmek'],
  telegramBackupHint: ['Yedek müşteri parolaları ve VPN yapılandırması gibi hassas veriler içerir. Yalnızca güvendiğin özel sohbet veya gruba gönder.', 'Backups contain sensitive data, including customer passwords and VPN settings. Send them only to a trusted private chat or group.', 'Копия содержит пароли клиентов и настройки VPN. Отправляйте её только в доверенный личный чат или группу.', 'Ätiýaçlyk nusgada müşderi parollary we VPN sazlamalary ýaly gizlin maglumatlar bar. Diňe ynamdar şahsy çat ýa-da topara iberiň.'],
  telegramTokenLabel: ['Telegram Bot Token', 'Telegram bot token', 'Токен Telegram-бота', 'Telegram bot tokeni'],
  telegramChatLabel: ['Telegram Chat ID', 'Telegram Chat ID', 'Chat ID Telegram', 'Telegram Chat ID'],
  backupIntervalLabel: ['Otomatik yedekleme aralığı', 'Automatic backup interval', 'Интервал резервного копирования', 'Awtomatik ätiýaçlyk aralygy'],
  backupOff: ['Kapalı', 'Off', 'Выкл.', 'Öçük'],
  backup5h: ['5 saatte bir', 'Every 5 hours', 'Каждые 5 часов', 'Her 5 sagatdan'],
  backup10h: ['10 saatte bir', 'Every 10 hours', 'Каждые 10 часов', 'Her 10 sagatdan'],
  backup24h: ['24 saatte bir', 'Every 24 hours', 'Каждые 24 часа', 'Her 24 sagatdan'],
  saveBackupSettings: ['Yedekleme ayarlarını kaydet', 'Save backup settings', 'Сохранить настройки копирования', 'Ätiýaçlyk sazlamalaryny sakla'],
  sendBackupNow: ['Şimdi yedekle ve Telegram’a gönder', 'Back up now and send to Telegram', 'Создать копию и отправить в Telegram', 'Indi ätiýaçlyk alyp Telegram-a iber'],
  backupMigration: ['Otomatik Telegram yedeklerin duraklatıldı. Mevcut programı sürdürmek için bir yedek parolası kaydet.', 'Scheduled Telegram backups are paused. Save a backup passphrase to resume the existing schedule.', 'Автоматические копии в Telegram приостановлены. Задайте пароль, чтобы возобновить отправку по прежнему расписанию.', 'Telegram-a awtomatik nusga ibermek duruzyldy. Öňki tertibi dowam etdirmek üçin ätiýaçlyk parolyny ýatda saklaň.'],
  backupOpen: ['Yedekleme ayarlarını aç', 'Open backup settings', 'Открыть настройки копий', 'Ätiýaçlyk sazlamalaryny aç'],
  backupKeyLabel: ['Yeni yedek parolası', 'New backup passphrase', 'Новый пароль резервных копий', 'Täze ätiýaçlyk paroly'],
  backupKeyConfirm: ['Yeni parolayı tekrarla', 'Repeat the new passphrase', 'Повторите новый пароль', 'Täze paroly gaýtalaň'],
  backupKeyRules: ['8–256 karakter kullan. Özel karakter gerekmez. Başta ve sonda boşluk bırakma. Kayıtlı tokeni veya parolayı korumak için ilgili alanı boş bırak.', 'Use 8–256 characters with no spaces at either end. Special characters are optional. Leave the token or passphrase blank to keep its saved value.', 'Используйте 8–256 символов без пробелов по краям. Спецсимволы необязательны. Чтобы сохранить текущий токен или пароль, оставьте соответствующее поле пустым.', '8–256 nyşan ulanyň. Ýörite nyşan gerek däl. Başynda we ahyrynda boşluk goýmaň. Öňki tokeni ýa-da paroly saklamak üçin degişli ýeri boş goýuň.'],
  backupKeyShort: ['Kısa parolaları tahmin etmek daha kolaydır. En az 16 karakter önerilir. Bu parolayla devam edilsin mi?', 'Shorter passphrases are easier to guess. We recommend at least 16 characters. Continue with this passphrase?', 'Короткий пароль легче подобрать. Рекомендуем не менее 16 символов. Продолжить с этим паролем?', 'Gysga paroly çaklamak has aňsat. Azyndan 16 nyşan ulanmak maslahat berilýär. Şu parol bilen dowam etmelimi?'],
  backupKeyStorage: ['Parolayı sunucudan ayrı, güvenli bir yerde sakla. VPS’te yalnızca root erişimli bir şifreleme anahtarı tutulur. Başka sunucuda veya parola değiştikten sonra yedeği açmak için o yedeğin eski parolası gerekir.', 'Keep a secure copy of the passphrase off the server. The VPS stores a derived encryption key accessible only to root. On a new server or after a password change, enter the original passphrase for that backup.', 'Сохраните пароль в безопасном месте вне сервера. На VPS хранится производный ключ с доступом только для root. На другом сервере или после смены пароля понадобится исходный пароль этой копии.', 'Paroly serwerden aýry, ygtybarly ýerde saklaň. VPS-de paroldan alnan açara diňe root girip bilýär. Başga serwerde ýa-da parol üýtgände şol nusgany açmak üçin öňki paroly giriziň.'],
  backupKeyNeeded: ['Yeni bir yedek parolası kaydet. O zamana kadar otomatik ve manuel Telegram gönderimleri kapalı.', 'Save a backup passphrase to enable manual and scheduled Telegram delivery.', 'Сохраните пароль резервных копий для ручной и автоматической отправки в Telegram.', 'Telegram-a el bilen we awtomatik ibermek üçin ätiýaçlyk parolyny ýatda saklaň.'],
  backupKeyReady: ['Telegram yedekleri şifreli gönderilir. Otomatik yedekleme kapalıyken de manuel gönderebilirsin.', 'Telegram backups are encrypted. Manual sending works even when the schedule is off.', 'Копии отправляются в Telegram в зашифрованном виде. Ручная отправка доступна даже при выключенном расписании.', 'Telegram-a diňe şifrlenen nusgalar iberilýär. Awtomatik ibermek öçük bolsa-da, el bilen iberip bilersiňiz.'],
  backupKeyMismatch: ['Yeni yedek parolaları eşleşmiyor.', 'Backup passphrases do not match.', 'Пароли резервных копий не совпадают.', 'Ätiýaçlyk parollary gabat gelmeýär.'],
  backupKeyInvalid: ['8–256 görünür karakter kullan. Başta ve sonda boşluk bırakma.', 'Use 8–256 printable characters with no spaces at either end.', 'Используйте 8–256 печатных символов без пробелов по краям.', '8–256 nyşan ulanyň. Başynda we ahyrynda boşluk goýmaň.'],
  backupKeyRotate: ['Yeni parola yalnızca bundan sonraki yedekler için geçerli. Önceki yedeklerin parolasını sakladın mı?', 'Only future backups will use the new passphrase. Have you kept the old passphrase for previous backups?', 'Новый пароль действует только для будущих копий. Вы сохранили прежний пароль для старых копий?', 'Täze parol diňe täze nusgalarda ulanylar. Öňki nusgalar üçin köne paroly sakladyňyzmy?'],
  backupSaveFailed: ['Ayarlar kaydedilemedi. Bot tokenini, sohbet kimliğini ve yedek parolasını kontrol et.', 'Could not save settings. Check the bot token, chat ID and backup passphrase.', 'Не удалось сохранить настройки. Проверьте токен бота, ID чата и пароль копий.', 'Sazlamalar ýatda saklanmady. Bot tokenini, söhbet ID-sini we ätiýaçlyk parolyny barlaň.'],
  backupSaveFirst: ['Göndermeden önce değişiklikleri kaydet.', 'Save changes before sending.', 'Перед отправкой сохраните изменения.', 'Ibermezden öň üýtgeşmeleri ýatda saklaň.'],
  restoreBackupLabel: ['Şifreli .ugbackup veya eski .zip yedeğini seç', 'Select an encrypted .ugbackup or legacy .zip file', 'Выберите зашифрованный файл .ugbackup или старую копию .zip', 'Şifrlenen .ugbackup ýa-da öňki .zip nusgasyny saýlaň'],
  restoreKeyLabel: ['Bu yedeğin parolası', 'Passphrase for this backup', 'Пароль этой копии', 'Şu nusganyň paroly'],
  restoreKeyHint: ['Aynı anahtar bu sunucuda kayıtlıysa boş bırakabilirsin. Buraya girdiğin parola yalnızca bu geri yüklemede kullanılır.', 'Leave blank if this server still has the matching key. A passphrase entered here is used for this restore only.', 'Если на сервере есть подходящий ключ, оставьте поле пустым. Введённый здесь пароль используется только для этого восстановления.', 'Şu serwerde degişli açar bar bolsa, boş goýup bilersiňiz. Bu ýere girizilen parol diňe şu dikeldiş üçin ulanylar.'],
  restoreLegacyHint: ['Eski ZIP dosyaları şifrelenmemiş olabilir. Yalnızca kaynağına güvendiğin yedekleri geri yükle.', 'Older ZIP files may be unencrypted. Restore only trusted archives.', 'Старые ZIP-файлы могут быть незашифрованными. Используйте только копии из надёжного источника.', 'Öňki ZIP nusgalary şifrlenmedik bolup biler. Diňe ygtybarly nusgalary dikeldiň.'],
  restoreCapacity: ['Yedek sınırı aşıldı. Geri yükleme, servisler durdurulmadan iptal edildi.', 'Backup limit exceeded. Restore was cancelled before stopping services.', 'Превышен лимит резервной копии. Восстановление отменено до остановки служб.', 'Ätiýaçlyk nusgasynyň çäginden geçildi. Hyzmatlar duruzylmazdan öň dikeldiş ýatyryldy.'],
  restoreRolledBack: ['Geri yükleme başarısız oldu. Önceki dosyalar ve servis durumları geri alındı.', 'Restore failed. Previous files and service states were recovered.', 'Восстановление не удалось. Возвращены прежние файлы и состояния служб.', 'Dikeldiş başa barmady. Öňki faýllar we hyzmat ýagdaýlary dikeldildi.'],
  restoreNeedsHelp: ['Otomatik geri alma tamamlanamadı. Yeniden denemeden önce VPS’teki emniyet yedeğini ve servisleri kontrol et.', 'Automatic rollback did not finish. Check the safety backup and services on the VPS before retrying.', 'Автоматический откат не завершён. Проверьте страховочную копию и службы на VPS перед повтором.', 'Awtomatik yzyna gaýtarmak tamamlanmady. Täzeden synanyşmazdan öň VPS-däki ätiýaçlyk nusgasyny we hyzmatlary barlaň.'],
  restoreRejected: ['Yedek doğrulanamadı. Dosyayı ve yedek oluşturulurken kullanılan parolayı kontrol et.', 'Backup validation failed. Check the file and the original passphrase.', 'Не удалось проверить копию. Проверьте файл и исходный пароль.', 'Nusgany barlap bolmady. Faýly we öňki paroly barlaň.'],
  backupStatusUnknown: ['Sonuç doğrulanamadı. Tekrar denemeden önce işlem durumunu kontrol et.', 'Result unconfirmed. Check the job status before retrying.', 'Результат не подтверждён. Перед повтором проверьте состояние операции.', 'Netije tassyklanmady. Täzeden synanyşmazdan öň amalyň ýagdaýyny barlaň.'],
  restoreBackupButton: ['Yedekten geri yükle', 'Restore from backup', 'Восстановить из копии', 'Ätiýaçlykdan dikelt'],
  backupConfigured: ['Telegram yedekleme ayarları kayıtlı.', 'Telegram backup is configured.', 'Резервное копирование Telegram настроено.', 'Telegram ätiýaçlyk sazlamasy düzüldi.'],
  backupNotConfigured: ['Telegram yedeklemesi henüz yapılandırılmadı.', 'Telegram backup is not configured.', 'Telegram не настроен.', 'Telegram ätiýaçlygy heniz düzülmedi.'],
  backupSettingsSaved: ['Telegram yedekleme ayarları kaydedildi.', 'Telegram backup settings saved.', 'Настройки Telegram сохранены.', 'Telegram ätiýaçlyk sazlamalary saklandy.'],
  backupSent: ['Telegram’a gönderildi: {name}', 'Sent to Telegram: {name}', 'Отправлено в Telegram: {name}', 'Telegram-a iberildi: {name}'],
  backupSentToast: ['Yedek dosyası Telegram’a gönderildi.', 'Backup sent to Telegram.', 'Архив отправлен в Telegram.', 'Ätiýaçlyk faýly Telegram-a iberildi.'],
  backupStarted: ['Yedekleme başlatıldı; Telegram’a gönderilince haber vereceğim.', 'Backup started; I’ll show when Telegram delivery completes.', 'Копирование запущено; после отправки появится статус.', 'Ätiýaçlyk başlady; Telegram-a iberilende habar bererin.'],
  backupSending: ['Yedek hazırlanıyor ve gönderiliyor…', 'Preparing and sending backup…', 'Подготовка и отправка копии…', 'Ätiýaçlyk taýýarlanylýar we iberilýär…'],
  backupFailed: ['Telegram yedeği gönderilemedi.', 'Telegram backup could not be sent.', 'Не удалось отправить копию в Telegram.', 'Telegram ätiýaçlygy iberilmedi.'],
  chooseBackup: ['Önce .ugbackup veya .zip dosyasını seç.', 'Select a .ugbackup or .zip file first.', 'Сначала выберите файл .ugbackup или .zip.', 'Ilki .ugbackup ýa-da .zip faýlyny saýlaň.'],
  confirmBackupRestore: ['Yedek panel ayarlarını ve kullanıcı kayıtlarını değiştirecek; VPN oturumları yeniden başlayabilir. Devam edilsin mi?', 'Restore will replace panel settings and customer records; VPN sessions may restart. Continue?', 'Восстановление заменит настройки и данные клиентов; VPN-сеансы могут перезапуститься. Продолжить?', 'Dikeltmek panel sazlamalaryny we müşderi maglumatlaryny çalşar; VPN sessiýalary täzeden başlap biler. Dowam etmelimi?'],
  backupRestoreFailed: ['Yedek geri yüklenemedi.', 'Backup restore failed.', 'Не удалось восстановить копию.', 'Ätiýaçlyk dikeldilmedi.'],
  backupRestored: ['Yedek geri yüklendi. Panel yeniden açılıyor.', 'Backup restored. The panel is restarting.', 'Копия восстановлена. Панель перезапускается.', 'Ätiýaçlyk dikeldildi. Panel täzeden açylýar.'],
  backupRestoreStarted: ['Geri yükleme başladı. Panel yeniden açıldığında işlem tamamlanacak.', 'Restore started. It will finish as the panel restarts.', 'Восстановление началось. Оно завершится при перезапуске панели.', 'Dikeltmek başlady. Panel täzeden başlanda tamamlanar.'],
  autoRefresh: ["Otomatik yenileme","Auto refresh","Автообновление","Awtomatik täzeleme"],
  refreshNow: ["Şimdi yenile","Refresh now","Обновить сейчас","Şu wagt täzele"],
  refreshCurrent: ["Mevcut: {value}","Current: {value}","Сейчас: {value}","Häzirki: {value}"],
  refreshManual: ["Sadece manuel yenileme","Manual refresh only","Только вручную","Diňe el bilen täzele"],
  refreshSeconds: ["{count} saniyede bir","Every {count} seconds","Каждые {count} сек.","Her {count} sekuntda"],
  refreshMinute: ["1 dakikada bir","Every minute","Каждую минуту","Her minutda"],
  profileQr: ["Profil QR kodu","Profile QR code","QR-код профиля","Profiliň QR kody"],
  qrTitle: ["{user} · Profil QR kodu","{user} · Profile QR code","{user} · QR-код профиля","{user} · Profiliň QR kody"],
  qrHint: ["Kamerayla taratıp kişisel kurulum sayfasını açın.","Scan to open the personal setup page.","Отсканируйте для открытия страницы установки.","Şahsy gurnama sahypasyny açmak üçin skanirläň."],
  qrDownload: ["QR kodunu kaydet","Save QR code","Сохранить QR-код","QR kody ýatda sakla"],
  qrShare: ["Paylaş","Share","Поделиться","Paýlaş"],
  qrFailed: ["QR kodu oluşturulamadı.","Could not generate QR code.","Не удалось создать QR-код.","QR kod döredilmedi."],
  clientHistory: ["Cihaz geçmişi (Clients)","Device history (Clients)","История устройств (Clients)","Enjamlaryň taryhy (Clients)"],
  clientHistoryTitle: ["{user} · Cihaz geçmişi","{user} · Device history","{user} · История устройств","{user} · Enjamlaryň taryhy"],
  clientHistoryHint: ["Son 30 bildirilen cihaz/istemci türü. Aynı bilgiyi bildiren fiziksel cihazlar ayırt edilemeyebilir.","Last 30 reported device/client types. Identical reported devices may not be distinguishable.","Последние 30 типов устройств. Устройства с одинаковыми данными могут быть неразличимы.","Soňky 30 habar berlen enjam görnüşi. Birmeňzeş maglumatly enjamlary tapawutlandyrmak mümkin bolman biler."],
  firstSeen: ["İlk görülme","First seen","Первое появление","Ilkinji görülen wagty"],
  lastSeen: ["Son görülme","Last seen","Последнее появление","Soňky görülen wagty"],
  noClientHistory: ["Henüz cihaz geçmişi yok.","No device history yet.","Истории устройств пока нет.","Enjam taryhy entek ýok."],
  accountSwitch: ['Hesap durumu', 'Account status', 'Статус аккаунта', 'Hasabyň ýagdaýy'],
  setupModelLabel: ['Kurulum · {model}', 'Setup · {model}', 'Настройка · {model}', 'Gurnama · {model}'],
  openConnectModelHint: ['Telefon modelini görmek için o telefonda müşterinin kişisel kurulum bağlantısını Chrome ile açıp OpenConnect seç. Tarayıcı model bildirirse kurulum bilgisi olarak görünür.', 'Open the customer’s personal setup link in Chrome on that phone and choose OpenConnect. If the browser shares a model, it appears with a setup label.', 'Откройте личную ссылку клиента в Chrome на этом телефоне и выберите OpenConnect. Если браузер сообщит модель, она появится с пометкой «Настройка».', 'Şol telefonda müşderiniň şahsy gurnama baglanyşygyny Chrome arkaly açyň we OpenConnect saýlaň. Brauzer modeli habar berse, ol «Gurnama» belligi bilen görkeziler.'],
  currentDevices: ['Bildirilen cihazlar', 'Reported devices', 'Устройства клиента', 'Habar berlen enjamlar'],
  historyDevices: ['Cihaz geçmişi', 'Device history', 'История устройств', 'Enjamlaryň taryhy'],
  repeatedLog: ['{count} kez tekrarlandı', 'Repeated {count} times', 'Повторено {count} раз', '{count} gezek gaýtalandy'],
  customerPrevious: ['Önceki', 'Previous', 'Назад', 'Öňki'],
  customerNext: ['Sonraki', 'Next', 'Далее', 'Indiki'],
  customerPageSize: ['Sayfa başına müşteri', 'Customers per page', 'Клиентов на странице', 'Her sahypadaky müşderi'],
  customerPageRange: ['{start}–{end} / {total} müşteri', '{start}–{end} / {total} customers', '{start}–{end} из {total}', '{start}–{end} / {total} müşderi'],
  customerPageLabel: ['Sayfa {page}', 'Page {page}', 'Страница {page}', 'Sahypa {page}'],
  accountPaused: ['Durduruldu', 'Disabled', 'Остановлен', 'Duryzylan'],
  expired: ['Süresi doldu', 'Expired', 'Срок истёк', 'Möhleti doldy'],
  daysPrompt: ['Aynı anda izin verilen cihaz sayısı (1–10):', 'Concurrent device limit (1–10):', 'Количество одновременных устройств (1–10):', 'Şol bir wagtda rugsat berilýän enjamlaryň sany (1–10):'],
  limitInvalid: ['Cihaz sınırı 1 ile 10 arasında olmalı.', 'Device limit must be from 1 to 10.', 'Лимит устройств должен быть от 1 до 10.', 'Enjam çägi 1 bilen 10 aralygynda bolmaly.'],
  device5: ['5 cihaz', '5 devices', '5 устройств', '5 enjam'],
  device6: ['6 cihaz', '6 devices', '6 устройств', '6 enjam'],
  device7: ['7 cihaz', '7 devices', '7 устройств', '7 enjam'],
  device8: ['8 cihaz', '8 devices', '8 устройств', '8 enjam'],
  device9: ['9 cihaz', '9 devices', '9 устройств', '9 enjam'],
  device10: ['10 cihaz', '10 devices', '10 устройств', '10 enjam'],
  showMoreHistory: ['Daha fazlası ({count})', 'Show more ({count})', 'Показать ещё ({count})', 'Has köp ({count})'],
  showLessHistory: ['Daralt', 'Show less', 'Свернуть', 'Ýygnamak'],
  rollbackTitle: ['Panel sürümleri ve geri alma', 'Panel versions and rollback', 'Версии панели и откат', 'Panel wersiýalary we yzyna gaýtarmak'],
  rollbackHint: ['Her güncellemeden önce panel kodu ve VPN yapılandırması kopyalanır. Müşteri veritabanı korunur.', 'Panel code and VPN configuration are snapshotted before updates. Customer database is preserved.', 'Перед обновлением сохраняется код и конфигурация VPN. База клиентов остаётся без изменений.', 'Täzelenmeden öň panel kody we VPN konfigurasiýasy saklanýar. Müşderi bazasy üýtgemeýär.'],
  rollbackButton: ['Bu sürüme dön', 'Roll back to this version', 'Откатить к версии', 'Şu wersiýa gaýt'],
  noSnapshots: ['Henüz kayıtlı geri dönüş sürümü yok.', 'No saved rollback snapshots yet.', 'Сохранённых копий пока нет.', 'Heniz yzyna gaýtmak nusgasy ýok.'],
  confirmRollback: ['Panel kodu önceki kayıtlı sürüme dönecek. Devam edilsin mi?', 'Panel code will return to the selected saved version. Continue?', 'Код панели будет возвращён к выбранной версии. Продолжить?', 'Panel kody saýlanan wersiýa gaýtarylar. Dowam etmelimi?'],
  rollbackStarted: ['Sürüm geri alma işlemi başlatıldı.', 'Rollback started.', 'Откат начат.', 'Wersiýany yzyna gaýtarmak başlady.'],
  rollbackFailed: ['Geri alma işlemi tamamlanamadı.', 'Rollback did not complete.', 'Откат не завершён.', 'Yzyna gaýtarmak tamamlanmady.'],
  statusOn: ['Açık', 'On', 'Вкл.', 'Açyk'],
  statusOff: ['Kapalı', 'Off', 'Выкл.', 'Öçük'],
  dtlsStatus: ['DTLS 443', 'DTLS 443', 'DTLS 443', 'DTLS 443'],
  ufwNotManaged: ['UFW yönetmiyor', 'UFW not managing', 'UFW не управляет', 'UFW dolandyrmaýar'],
};
const sessionWords = {
  liveDevices: ['Açık oturumlar', 'Active sessions', 'Активные сеансы', 'Işjeň sessiýalar'],
  noLiveDevices: ['Açık oturum yok.', 'No active sessions.', 'Нет активных сеансов.', 'Işjeň sessiýa ýok.'],
  sessionGateway: ['VPN giriş tüneli', 'VPN gateway', 'Входной туннель VPN', 'VPN giriş tuneli'],
  limitReview: ['Oturumları incele', 'Review sessions', 'Проверить сеансы', 'Sessiýalary barla'],
  limitAccount: ['{user} · Cihaz sınırı', '{user} · Device limit', '{user} · Лимит устройств', '{user} · Enjam çägi'],
  limitReviewLoading: ['Açık oturumlar kontrol ediliyor…', 'Checking active sessions…', 'Проверяем активные сеансы…', 'Işjeň sessiýalar barlanýar…'],
  limitChoose: [
    'Kapatılacak oturumları seç. İşaretlemediğin oturumlar açık kalır.',
    'Select the sessions to disconnect. Unchecked sessions will stay connected.',
    'Выберите сеансы для отключения. Остальные останутся активными.',
    'Ýapyljak sessiýalary saýla. Saýlamadyk sessiýalaryň işjeň galar.'
  ],
  limitCount: ['{chosen} / {required} seçildi', '{chosen} / {required} selected', 'Выбрано {chosen} из {required}', '{chosen} / {required} saýlandy'],
  limitNoDisconnect: ['Bu değişiklik için oturum kapatmak gerekmiyor.', 'No sessions need to be disconnected.', 'Отключать сеансы не требуется.', 'Sessiýalary ýapmak gerek däl.'],
  limitDisconnect: ['Seçilenleri kapat ve kaydet', 'Disconnect selected and save', 'Отключить выбранные и сохранить', 'Saýlananlary ýap we ýatda sakla'],
  limit_changed: [
    'Oturumlar veya sınır değişti. Güncel listeyi alıp tekrar seç.',
    'Sessions or the limit changed. Refresh the list and choose again.',
    'Сеансы или лимит изменились. Обновите список и повторите выбор.',
    'Sessiýalar ýa-da çäk üýtgedi. Sanawy täzeläp, gaýtadan saýla.'
  ],
  limit_unavailable: [
    'Oturumlar doğrulanamadı. Yeni bağlantılar için bir dakika bekleyip yenile.',
    'Could not verify sessions. For new connections, wait a minute and refresh.',
    'Не удалось проверить сеансы. Для новых подключений подождите минуту и обновите список.',
    'Sessiýalar barlanyp bilinmedi. Täze birikmeler üçin bir minut garaşyp, sanawy täzele.'
  ],
  limit_pending: [
    'Önceki kapatma işlemi sürüyor. Biraz sonra yenile.',
    'A previous disconnect is still pending. Refresh in a moment.',
    'Предыдущее отключение ещё выполняется. Обновите список позже.',
    'Öňki ýapmak amaly dowam edýär. Birazdan täzele.'
  ],
  limit_selection: ['Seçim doğrulanamadı. Tekrar seç.', 'Could not verify your selection. Choose again.', 'Не удалось проверить выбор. Выберите снова.', 'Saýlawy barlap bolmady. Gaýtadan saýla.'],
  limitExpired: ['Listenin süresi doldu. Yenileyip tekrar seç.', 'This list expired. Refresh and choose again.', 'Список устарел. Обновите и выберите снова.', 'Sanawyň möhleti gutardy. Täzeläp, gaýtadan saýla.'],
  limitCheckResult: [
    'İşlem sonucu doğrulanamadı. Tekrar denemeden önce müşteri listesini yenile.',
    'Could not confirm the result. Refresh the customer list before trying again.',
    'Результат не подтверждён. Перед повтором обновите список клиентов.',
    'Netije tassyklanmady. Gaýtadan synanyşmazdan öň müşderileriň sanawyny täzele.'
  ],
  limitClosed: ['Kapatılan oturumlar', 'Disconnected sessions', 'Завершённые сеансы', 'Ýapylan sessiýalar'],
  limitQueued: ['Sunucu onayı bekleyenler', 'Awaiting server confirmation', 'Ждут подтверждения сервера', 'Serweriň tassyklamagyna garaşylýar'],
  limitUnconfirmed: ['Kapanışı doğrulanamayanlar', 'Disconnects not confirmed', 'Отключение не подтверждено', 'Ýapylmagy tassyklanmady'],
};
const migrationWords = {
  migrationTitle:['Tam panel yedeği ve VPS taşıma','Full panel backup and VPS migration','Полная копия панели и перенос на VPS','Paneliň doly nusgasy we VPS-e göçürmek'],
  migrationSource:['1 · Yedek al','1 · Back up','1 · Создать копию','1 · Nusga al'],
  migrationTarget:['2 · Yeni VPS','2 · New VPS','2 · Новый VPS','2 · Täze VPS'],
  migrationScope:[
    'Müşterileri, panel ayarlarını ve varsa WireGuard yapılandırmasıyla merkez anahtarını tek şifreli dosyada indir. Telegram’a gönderilmez.',
    'Download customers, panel settings and any WireGuard and hub keys in one encrypted file. This file stays out of Telegram.',
    'Скачайте данные клиентов, настройки панели и имеющиеся ключи WireGuard и хаба в одном зашифрованном файле. В Telegram он не отправляется.',
    'Müşderileri, panel sazlamalaryny we bar bolsa WireGuard sazlamalary bilen merkeziň açaryny bir şifrlenen faýla ýükläp al. Faýl Telegram-a iberilmeýär.'
  ],
  migrationNewKey:['Taşıma parolası','Migration passphrase','Пароль переноса','Göçürmek üçin parol'],
  migrationRules:[
    '12–256 karakter kullan. Başta ve sonda boşluk bırakma. Parolayı dosyadan ayrı sakla. Parola unutulursa yedek açılamaz.',
    'Use 12–256 characters with no spaces at either end. Store the passphrase separately. You need it to open the backup.',
    'Введите от 12 до 256 символов без пробелов по краям. Храните пароль отдельно. Без него копия не откроется.',
    'Başynda we ahyrynda boşluk goýman 12–256 nyşan giriz. Paroly faýldan aýratyn sakla. Parol bolmasa nusga açylmaz.'
  ],
  migrationDownload:['Şifreli yedeği indir','Download encrypted backup','Скачать зашифрованную копию','Şifrlenen nusgany ýükläp al'],
  migrationDownloaded:[
    'İndirme başladı. Dosyayı sakla ve yeni panelde “2 · Yeni VPS” bölümünü aç.',
    'Download started. Keep the file and open “2 · New VPS” on the new panel.',
    'Скачивание началось. Сохраните файл и откройте «2 · Новый VPS» в новой панели.',
    'Ýüklenip başlandy. Faýly sakla we täze panelde «2 · Täze VPS» bölümini aç.'
  ],
  migrationExportError:[
    'Yedek hazırlanamadı. Disk alanını, tünel dosyalarını ve merkez anahtarını kontrol et.',
    'Could not create the backup. Check free space, tunnel files and the hub key.',
    'Не удалось создать копию. Проверьте место на диске, файлы туннелей и ключ хаба.',
    'Nusga döredilmedi. Boş ýeri, tunel faýllaryny we merkeziň açaryny barla.'
  ],
  migrationTargetHint:[
    'Yeni VPS’e aynı sürümde boş bir panel kur. Tünel merkezini henüz başlatma. Dosyayı burada da sınayabilirsin.',
    'Install a clean panel of the same version on the new VPS. Leave the hub off. You can also test the file here.',
    'Установите на новый VPS чистую панель той же версии. Пока не запускайте хаб. Файл можно проверить и здесь.',
    'Täze VPS-e şol wersiýadaky boş paneli gur. Tunel merkezini entek işletme. Faýly şu ýerde hem barlap bilersiň.'
  ],
  migrationArchive:['Taşıma yedeği (.ugbackup)','Migration file (.ugbackup)','Файл переноса (.ugbackup)','Göçürme faýly (.ugbackup)'],
  migrationCheck:['Deneme geri yüklemesi yap','Test restore','Проверить восстановление','Dikeltmegi synap gör'],
  migrationCheckHint:[
    'Yedek geçici bir alanda kontrol edilir. Mevcut veriler değişmez.',
    'The backup is checked in temporary storage. Existing data stays in place.',
    'Проверка идёт во временной папке. Текущие данные не меняются.',
    'Nusga wagtlaýyn ýerde barlanýar. Häzirki maglumatlar üýtgemeýär.'
  ],
  migrationValid:['Yedek ve hedef hazır','Backup and destination ready','Копия и сервер готовы','Nusga we serwer taýýar'],
  migrationBlocked:['Bu sunucuya geri yüklenemiyor','Restore blocked on this server','На этот сервер восстановить нельзя','Bu serwere dikeltmek mümkin däl'],
  migrationInvalid:[
    'Dosya doğrulanamadı. Tam taşıma yedeğini ve bu yedeğin parolasını kontrol et.',
    'Could not verify the file. Check the full migration backup and its passphrase.',
    'Файл не прошёл проверку. Проверьте полную копию для переноса и её пароль.',
    'Faýl tassyklanmady. Doly göçürme nusgasyny we onuň parolyny barla.'
  ],
  migrationExpired:['Hedef veya dosya değişmiş olabilir. Denemeyi tekrarla.', 'Run the test again. The destination or file may have changed.', 'Повторите проверку. Сервер или файл могли измениться.', 'Gaýtadan barla. Serwer ýa-da faýl üýtgän bolmagy mümkin.'],
  migrationUsers:['Müşteriler','Customers','Клиенты','Müşderiler'],
  migrationTunnels:['Tüneller','Tunnels','Туннели','Tuneller'],
  migrationNodes:['Node’lar','Nodes','Узлы','Nodlar'],
  migrationLimits:['Hesap ayar dosyaları','Account settings files','Файлы настроек аккаунтов','Hasap sazlama faýllary'],
  migrationTraffic:['Trafik kayıtları','Traffic records','Записи трафика','Trafik ýazgylary'],
  migrationFiles:['Dosyalar','Files','Файлы','Faýllar'],
  migrationSize:['Açılmış boyut','Unpacked size','После распаковки','Açylandan soňky ölçeg'],
  migrationHub:['Merkez kimliği','Hub identity','Идентификатор хаба','Merkeziň açary'],
  migrationIncluded:['Dahil','Included','Включён','Goşuldy'],
  migrationAbsent:['Yok','Absent','Отсутствует','Ýok'],
  migrationSessions:['Önce hedefteki aktif oturumların bitmesini bekle.', 'Wait for active sessions on this server to end.', 'Дождитесь завершения активных сеансов на этом сервере.', 'Bu serwerdäki işjeň sessiýalaryň tamamlanmagyna garaş.'],
  migrationNotEmpty:['Yalnızca yeni kurulmuş boş bir panel kullan.', 'Use a fresh, empty panel.', 'Нужна новая пустая панель.', 'Täze gurlan boş paneli ulan.'],
  migrationUnknownSessions:['Açık oturum sayısı doğrulanamadı. VPN hizmetini kontrol et.', 'Session count unavailable. Check the VPN service.', 'Не удалось проверить сеансы. Проверьте службу VPN.', 'Açyk sessiýalar tassyklanmady. VPN hyzmatyny barla.'],
  migrationNoSpace:['Hedefte yeterli disk alanı yok.', 'Insufficient space on the destination.', 'На новом сервере мало места.', 'Täze serwerde ýeterlik ýer ýok.'],
  migrationConflict:['Hedefte bir WireGuard kimliği veya yapılandırması var.', 'The destination already has a WireGuard identity or configuration.', 'На сервере уже есть ключи или настройки WireGuard.', 'Bu serwerde WireGuard açarlary ýa-da sazlamalary bar.'],
  migrationVersion:['Kaynak ve hedef panel sürümleri aynı olmalı.', 'Both panels must run the same version.', 'Версии обеих панелей должны совпадать.', 'Iki paneliň wersiýalary deň bolmaly.'],
  migrationNext:[
    'Eski sunucudaki oturumların bitmesini bekle. Veriler değiştiyse yeni yedek alıp denemeyi tekrarla. Eski sunucuyu kapat. Geri yüklemeden sonra DNS’i yeni VPS’e yönlendir.',
    'Wait for sessions to end. If the data changed, back up and test again. Take the old server offline. After restoring, point DNS to the new VPS.',
    'Дождитесь окончания сеансов. Если данные изменились, создайте и проверьте новую копию. Выключите прежний сервер. После восстановления направьте DNS на новый VPS.',
    'Sessiýalaryň gutarmagyna garaş. Maglumat üýtgän bolsa, täze nusga alyp gaýtadan barla. Öňki serweri öçür. Dikeldilenden soň DNS-i täze VPS-e gönükdir.'
  ],
  migrationHubNext:[
    'Geri yüklemeden sonra --tunnel-hub kurulumunu ana adresle çalıştır. Aynı kimliği iki sunucuda açma.',
    'After restoring, run --tunnel-hub with the main address. Keep the hub identity active on one server only.',
    'После восстановления запустите --tunnel-hub с основным адресом. Не включайте один хаб на двух серверах.',
    'Dikeldilenden soň esasy salgy bilen --tunnel-hub gurnamasyny işlet. Bir merkezi iki serwerde işletme.'
  ],
  migrationWindow:['Deneme sonucu 10 dakika geçerli.', 'Test results are valid for 10 minutes.', 'Проверка действительна 10 минут.', 'Barlag netijesi 10 minut güýjünde.'],
  migrationRepeat:['Onay için yedek parolasını yeniden gir','Re-enter the backup passphrase','Ещё раз введите пароль копии','Nusganyň parolyny täzeden giriz'],
  migrationOffline:['Eski sunucuyu kapattım. Bu panel yeni ve boş.', 'I took the old server offline. This panel is new and empty.', 'Я выключил прежний сервер. Эта панель новая и пустая.', 'Öňki serweri öçürdim. Bu panel täze we boş.'],
  migrationApply:['Bu VPS’e geri yükle','Restore to this VPS','Восстановить на этом VPS','Şu VPS-e dikelt'],
  migrationConfirm:[
    'Bu paneldeki veriler ve yönetici hesabı yedekten değiştirilecek. Bu sunucunun HTTPS sertifikası ve Telegram ayarları korunacak. Eski panelin yönetici bilgileriyle yeniden giriş yapman gerekebilir.',
    'The backup will replace panel data and the administrator account. This server keeps its HTTPS certificate and Telegram settings. You may need to sign in again using the old panel’s credentials.',
    'Копия заменит данные панели и учётную запись администратора. Сертификат HTTPS и настройки Telegram этого сервера сохранятся. Может потребоваться вход с данными старой панели.',
    'Panel maglumatlary we dolandyryjy hasaby nusgadakylar bilen çalşylar. Bu serweriň HTTPS şahadatnamasy we Telegram sazlamalary saklanar. Öňki paneliň maglumatlary bilen täzeden girmek gerek bolup biler.'
  ],
  storageTitle:['Disk ve sürüm yedekleri','Disk and software backups','Диск и копии версий','Disk we wersiýa nusgalary'],
  storageSpace:['{free} boş · Toplam {total}', '{free} free of {total}', 'Свободно {free} из {total}', '{total} ýerden {free} boş'],
  storageSummary:['{count} geri dönüş kopyası · {size}', 'Rollback copies · {count} · {size}', 'Копии для отката · {count} · {size}', 'Yza gaýdyş nusgalary · {count} · {size}'],
  storageMain:['Ana disk','Main disk','Основной диск','Esasy disk'],
  storageData:['Müşteri verileri','Customer data','Данные клиентов','Müşderi maglumatlary'],
  storageBackup:['Yerel yedekler','Local backups','Локальные копии','Ýerli nusgalar'],
  storageStaging:['Geçici alan','Temporary space','Временное хранилище','Wagtlaýyn ýer'],
  storageEncrypted:['{count} şifreli','{count} encrypted','Зашифровано · {count}','{count} şifrlenen'],
  storageKeyReady:[
    'Güncelleme ve geri yükleme öncesi yeni veri yedekleri, yedek parolanla şifrelenir. Eski parolaları sakla.',
    'New data backups before updates and restores use your backup passphrase. Keep previous passphrases.',
    'Новые копии данных перед обновлением и восстановлением шифруются паролем резервных копий. Сохраните прежние пароли.',
    'Täzelemezden we dikeltmezden öň täze maglumat nusgalary ätiýaçlyk parolyň bilen şifrlenýär. Öňki parollary sakla.'
  ],
  storageKeyMissing:[
    'Güncelleme ve geri yükleme öncesi veri yedekleri şifresiz ZIP olarak saklanır. Yeni kopyaları korumak için yedek parolası ayarla.',
    'Data backups before updates and restores are unencrypted ZIPs. Set a backup passphrase to protect future copies.',
    'Перед обновлением и восстановлением данные сохраняются в ZIP без шифрования. Задайте пароль для защиты новых копий.',
    'Täzelemezden we dikeltmezden öň maglumatlar şifrlenmedik ZIP görnüşinde saklanýar. Täze nusgalary goramak üçin parol belle.'
  ],
  storageKeyUnavailable:[
    'Yedek anahtarı doğrulanamadı. Yerel güvenlik kopyaları şifresiz ZIP olarak saklanır. Yedekleme ayarlarını kontrol et.',
    'The backup key could not be verified. Local safety copies are unencrypted ZIPs. Check backup settings.',
    'Ключ не удалось проверить. Локальные страховочные копии сохраняются в ZIP без шифрования. Проверьте настройки.',
    'Nusga açary barlanmady. Ýerli ätiýaçlyk nusgalary şifrlenmedik ZIP görnüşinde saklanýar. Sazlamalary barla.'
  ],
  storageQuarantine:[
    'Ek olarak {count} şifresiz kurtarma dosyası var. Bu dosyaları yalnızca sunucu yöneticisi açmalı.',
    'There are also {count} unencrypted recovery files. Limit access to the server administrator.',
    'Незашифрованные файлы аварийного восстановления · {count}. Доступ нужен только администратору сервера.',
    'Şifrlenmedik dikeldiş faýllary · {count}. Diňe serwer dolandyryjysyna giriş rugsadyny ber.'
  ],
  storageExistingZip:[
    'Mevcut ZIP’ler otomatik şifrelenmez. Erişimi sınırla ve şifreli bir kopyayı doğrula.',
    'Existing ZIPs are not encrypted automatically. Restrict access and verify an encrypted copy.',
    'Существующие ZIP не шифруются автоматически. Ограничьте доступ и проверьте зашифрованную копию.',
    'Öňki ZIP faýllary awtomatiki şifrlenmeýär. Girişi çäklendir we şifrlenen nusgany barla.'
  ],
  storageLocal:[
    'Yerel veri yedekleri · {count} adet · {size} · {zip} şifresiz ZIP',
    'Local data backups · {count} copies · {size} · {zip} unencrypted ZIPs',
    'Локальные копии данных · {count} шт. · {size} · ZIP без шифрования · {zip}',
    'Ýerli maglumat nusgalary · {count} sany · {size} · {zip} şifrlenmedik ZIP'
  ],
  capacityCustomer:['Müşteri ayar dosyaları','Customer settings files','Файлы настроек клиентов','Müşderi sazlama faýllary'],
  capacityOrdinary:['Diğer dosyalar','Other files','Остальные файлы','Beýleki faýllar'],
  capacityLinks:['Sertifika bağlantıları','Certificate links','Ссылки на сертификаты','Sertifikat baglanyşyklary'],
  capacityFile:['En büyük dosya','Largest file','Самый большой файл','Iň uly faýl'],
  capacityExpanded:['Açılmış veri','Uncompressed data','Распакованные данные','Gysylmadyk maglumatlar'],
  capacityZip:['Son yerel ZIP boyutu','Last local ZIP size','Размер последнего локального ZIP','Soňky ýerli ZIP faýlynyň ölçegi'],
  capacityEstimate:[
    'Yedek sınırı tahmini · {kind} · %{percent} kullanıldı · {left} kaldı',
    'Estimated backup usage · {kind} · {percent}% used · {left} left',
    'Оценка лимита копии · {kind} · занято {percent}% · осталось {left}',
    'Nusga çäginiň çaklamasy · {kind} · {percent}% ulanyldy · {left} galdy'
  ],
  capacityWarning:[
    'Yedek kapasitesi azaldı. Güncellemeden önce {kind} sınırını kontrol et.',
    'Backup capacity is low. Check the limit for {kind} before updating.',
    'Мало места в резервной копии. Перед обновлением проверьте лимит «{kind}».',
    'Nusga üçin ýer azalýar. Täzelemezden öň «{kind}» çägini barla.'
  ],
  capacityUnknown:[
    'Yedek kapasitesi ölçülemedi. Yerel yedek dizinini ve izinlerini kontrol et.',
    'Backup capacity unavailable. Check the local backup directory and permissions.',
    'Не удалось оценить объём копии. Проверьте папку резервных копий и права доступа.',
    'Nusga üçin ýer ölçelmedi. Ýerli nusga bukjasyny we rugsatlaryny barla.'
  ],
  storageWarning:['Disk alanı azalıyor. Yedeklemeden veya güncellemeden önce yer aç.', 'Low disk space. Free up space before backing up or updating.', 'Мало места на диске. Освободите место перед копированием или обновлением.', 'Diskde ýer azalýar. Nusga almazdan ýa-da täzelemezden öň ýer boşat.'],
  storageKeep:['Saklanacak son sürüm yedeği sayısı','Most recent software copies to keep','Сколько последних копий хранить','Saklanjak soňky wersiýa nusgalarynyň sany'],
  storageOff:['Otomatik temizleme kapalı','Automatic cleanup off','Автоочистка отключена','Awtomatiki arassalamak öçük'],
  storageHint:[
    'Kaydetmek dosya silmez. Seçtiğin sayı yalnızca başarılı güncellemeden sonra temizlenen yazılım kopyaları içindir. Doğrulanmış geri dönüş kopyası ve eski biçimli arşivler korunur. Veri yedekleri için her biçimde son 30 kopya saklanır.',
    'Saving deletes nothing. The limit applies only to software copies after successful updates. The verified rollback copy and legacy formats are kept. Data backups retain the last 30 copies per format.',
    'При сохранении файлы не удаляются. Лимит действует только для копий ПО после успешного обновления. Проверенная копия для отката и старые форматы сохраняются. Для данных хранятся последние 30 копий каждого формата.',
    'Saklanyňda faýl pozulmaz. Çäk diňe üstünlikli täzelenmeden soň programma nusgalaryna degişlidir. Barlanan yza gaýdyş nusgasy we köne görnüşler saklanar. Maglumatlaryň her görnüşi üçin soňky 30 nusga saklanýar.'
  ],
  storageSaved:['Saklama ayarı kaydedildi.', 'Retention setting saved.', 'Настройки хранения сохранены.', 'Saklama sazlamasy ýazyldy.'],
  storageFailed:['Disk ve saklama ayarları doğrulanamadı. Yenile.', 'Could not verify disk and retention settings. Refresh to retry.', 'Не удалось проверить диск и настройки хранения. Обновите данные.', 'Disk we saklama sazlamalary tassyklanmady. Täzele.']
};
const backupSummaryWords = {
  backupSummaryTitle: ['Telegram yedekleri', 'Telegram backups', 'Копии в Telegram', 'Telegram nusgalary'],
  backupDestination: [
    'Teslimat geçmişi yalnızca kayıtlı bot ve sohbet içindir.',
    'Delivery history covers only the saved bot and chat.',
    'История доставки относится только к сохранённому боту и чату.',
    'Eltme taryhy diňe ýazdyrylan bota we söhbetdeşlige degişlidir.'
  ],
  backupPendingDestination: [
    'Hedef değişti. Geçmiş, formdaki yeni hedefe ait olmayabilir.',
    'The destination has changed. This history may differ from the destination in the form.',
    'Адресат изменился. История может не относиться к получателю, указанному в форме.',
    'Salgy üýtgedi. Bu taryh şu wagt girizilen salga degişli bolman biler.'
  ],
  backupLastSuccess: ['Son başarılı yedek', 'Last successful backup', 'Последняя успешная копия', 'Soňky üstünlikli nusga'],
  backupNextRun: ['Sonraki otomatik yedek', 'Next automatic backup', 'Следующая автокопия', 'Indiki awtomatik nusga'],
  backupLastFailure: ['Son hata', 'Last failure', 'Последняя ошибка', 'Soňky ýalňyşlyk'],
  backupNoneSent: ['Henüz gönderilmedi', 'None sent yet', 'Ещё не отправлялись', 'Entek iberilmedi'],
  backupNoFailure: ['Kayıtlı hata yok', 'No recorded failures', 'Ошибок нет', 'Ýalňyşlyk ýok'],
  backupManualKind: ['Manuel', 'Manual', 'Вручную', 'El bilen'],
  backupAutoKind: ['Otomatik', 'Automatic', 'Автоматически', 'Awtomatik'],
  backupPaused: ['Parola bekleniyor', 'Passphrase needed', 'Требуется пароль', 'Parol gerek'],
  backupDue: ['Saatlik kontrol bekleniyor', 'Awaiting the hourly check', 'Ожидает ежечасной проверки', 'Sagatlyk barlaga garaşýar'],
  backupOverdue: ['Gecikti', 'Overdue', 'Задерживается', 'Gijikdi'],
  backupWorkerFailed: ['Yedekleme başlatılamadı.', 'Backup could not start.', 'Не удалось запустить копирование.', 'Nusga almak başartmady.'],
  backupDeliveryFailed: ['Yedek oluşturulamadı veya Telegram’a gönderilemedi.', 'Could not create or send the backup to Telegram.', 'Не удалось создать копию или отправить её в Telegram.', 'Nusgany döretmek ýa-da Telegram-a ibermek başartmady.'],
  backupRefreshFailed: ['Durum yenilenemedi. Bilgiler güncel olmayabilir.', 'Refresh failed. Details may be outdated.', 'Не удалось обновить статус. Данные могут устареть.', 'Ýagdaý täzelenmedi. Maglumatlar könelişen bolup biler.'],
  backupScheduleNote: [
    'Saatler cihazının yerel saatine göredir. Sunucu otomatik yedekleme zamanını saatte bir kontrol eder.',
    'Times are local to your device. The server checks for due backups once an hour.',
    'Время указано по часам устройства. Сервер проверяет расписание раз в час.',
    'Wagt enjamyň ýerli wagty bilen görkezilýär. Serwer tertibi her sagatda bir gezek barlaýar.'
  ],
};
const cardWords = {
  convertToNode89:['Node’a dönüştür','Convert to node','Преобразовать в узел','Noda öwür'],
  convertToGateway89:['Tünele dönüştür','Convert to tunnel','Преобразовать в туннель','Tunele öwür'],
  conversionIssue89:['Dönüşüm kodu oluştur','Create conversion code','Создать код преобразования','Öwrülişik koduny döret'],
  conversionCode89:['Tek kullanımlık dönüşüm kodu','One-time conversion code','Одноразовый код преобразования','Bir gezeklik öwrülişik kody'],
  conversionCopied89:['Dönüşüm kodu kopyalandı.','Conversion code copied.','Код преобразования скопирован.','Öwrülişik kody göçürildi.'],
  conversionWarning89:[
    'Sunucu adını ve adresini kontrol et. Dönüşüm, bu sunucuda kurulum komutunu çalıştırınca başlar. Betik mevcut yapılandırmayı yedekler. Geçiş sırasında yeni bağlantılar geçici olarak durur ve açık oturumların bitmesi beklenir.',
    'Check the server name and address. Conversion starts when you run the installer on this server. It backs up the current configuration. During the switch, new connections are temporarily paused while existing sessions finish.',
    'Проверьте имя и адрес сервера. Преобразование начнётся после запуска команды установки на этом сервере. Скрипт сохранит резервную копию настроек. При переходе новые подключения временно приостанавливаются до завершения открытых сеансов.',
    'Serweriň adyny we salgysyny barla. Öwrülişik şu serwerde gurnama buýrugyny işledeniňde başlanýar. Skript häzirki sazlamalaryň ätiýaçlyk nusgasyny alýar. Geçiş wagtynda täze birikmeler wagtlaýyn saklanýar we açyk sessiýalaryň gutarmagyna garaşylýar.'],
  conversionHelp89:[
    'Komutu bu sunucuda çalıştır. Kodu yalnızca kurulum sorunca yapıştır. Pencereyi kapatınca kod gizlenir. İşlem yarıda kalırsa aynı komutu yeniden çalıştır.',
    'Run the command on this server. Paste the code only when prompted by the installer. Closing this window hides the code. If interrupted, run the same command again.',
    'Выполните команду на этом сервере. Вставьте код только по запросу установщика. При закрытии окна код исчезнет. Если установка прервётся, повторите команду.',
    'Buýrugy şu serwerde işlet. Kody diňe gurnaýjy soranda goý. Penjiräni ýapanyňda kod gizlener. Amal ýarym galsa, şol buýrugy gaýtadan işlet.'],
  conversionExpired89:['Kodun süresi doldu. Yeni bir kod oluştur.','Code expired. Create a new code.','Срок действия кода истёк. Создайте новый код.','Koduň möhleti gutardy. Täze kod döret.'],
  conversion_invalid:['Dönüşüm isteği geçersiz.','Invalid conversion request.','Неверный запрос на преобразование.','Öwrülişik talaby nädogry.'],
  conversion_busy:['Bu sunucuda başka bir işlem sürüyor. Bitmesini bekle.','Another operation is in progress on this server. Wait for it to finish.','На сервере уже выполняется операция. Дождитесь её завершения.','Bu serwerde başga amal dowam edýär. Gutarmagyna garaş.'],
  conversion_unavailable:['Bu sunucu dönüşüm için hazır değil. Durumunu ve uyumluluğunu kontrol et.','This server is not ready for conversion. Check its status and compatibility.','Сервер не готов к преобразованию. Проверьте состояние и совместимость.','Bu serwer öwrülişige taýýar däl. Ýagdaýyny we gabat gelişini barla.'],
  conversion_changed:['Sunucu bilgileri değişti. Listeyi yenile ve tekrar kontrol et.','Server details changed. Refresh the list and check again.','Данные сервера изменились. Обновите список и проверьте ещё раз.','Serwer maglumatlary üýtgedi. Sanawy täzeläp, gaýtadan barla.'],
  nodeBulkAccess90:['Toplu node erişimi','Bulk node access','Групповой доступ к узлам','Toparlaýyn nod rugsady'],
  allServers90:['Tüm sunucular','All servers','Все серверы','Ähli serwerler'],
  cardSearch:['Sunucu ara','Find server','Поиск сервера','Serwer gözle'],
  cardSort:['Sunucuları sırala','Sort servers','Порядок серверов','Serwerleri tertiple'],
  pinsFirst90:['Önce sabitlenenler','Pinned first','Сначала закреплённые','Ilki berkidilenler'],
  serverToday90:['Bugün','Today','Сегодня','Şu gün'],
  serverYesterday90:['Dün','Yesterday','Вчера','Düýn'],
  serverEmpty90:['Henüz sunucu yok.','No servers yet.','Серверов пока нет.','Entek serwer ýok.'],
  serverSessions90:['Oturum kapasitesi','Session capacity','Лимит сеансов','Sessiýa sygymy'],
  cardLatest:['En yeni','Newest first','Сначала новые','Iň täze'],
  cardMost:['En çok müşteri','Most customers','Больше клиентов','Iň köp müşderi'],
  cardFewest:['En az müşteri','Fewest customers','Меньше клиентов','Iň az müşderi'],
  cardOnline:['En çok çevrimiçi','Most online','Больше онлайн','Iň köp onlaýn'],
  cardIssues:['Önce sorunlular','Issues first','Сначала сбои','Ilki näsazlar'],
  cardEmpty:['Eşleşen sunucu yok.','No matching servers.','Серверы не найдены.','Gabat gelýän serwer ýok.'],
  cardEdit:['Kartı düzenle','Edit card','Изменить карточку','Kartany üýtget'],
  cardAlias:['Tünel adı (isteğe bağlı)','Tunnel name (optional)','Имя туннеля (необязательно)','Tuneliň ady (hökmany däl)'],
  cardAliasHint:[
    'En fazla 48 karakter. Yalnızca panelde görünür. VPN adresi değişmez.',
    'Up to 48 characters. Only visible in this panel. The VPN address stays the same.',
    'До 48 символов. Имя видно только в панели. Адрес VPN не изменится.',
    'Iň köp 48 nyşan. Diňe panelde görünýär. VPN salgysy üýtgemeýär.'
  ],
  cardPublicName:['Müşterinin göreceği ad (isteğe bağlı)','Customer-facing name (optional)','Имя для клиентов (необязательно)','Müşderä görünýän at (hökmany däl)'],
  cardPublicHint:[
    'Kurulum ekranında görünür. En fazla 48 karakter. Alan adı ve bağlantı değişmez.',
    'Shown on the setup screen. Up to 48 characters. The domain and connection stay the same.',
    'Отображается при настройке. До 48 символов. Домен и подключение не изменятся.',
    'Gurnama ekranynda görünýär. Iň köp 48 nyşan. Domen we birikme üýtgemeýär.'
  ],
  cardPublicInvalid:[
    'En az bir harf kullanın. Yalnızca harf, rakam ve boşluk girin. Örneğin Almanya 2 yazabilirsiniz.',
    'Use at least one letter. Only letters, digits and spaces are allowed. Try Germany 2.',
    'Нужна хотя бы одна буква. Допускаются только буквы, цифры и пробелы. Например, Германия 2.',
    'Iň azyndan bir harp ulanyň. Diňe harplara, sanlara we boşluklara rugsat berilýär. Mysal üçin, Germaniýa 2.'
  ],
  cardTarget:['Müşteri hedefi','Customer target','Плановое число клиентов','Müşderi sanynyň maksady'],
  cardTargetHint:[
    'Doluluk atanan müşterilere göre hesaplanır. 0 ile gösterge kapanır. Hedef, bağlantıları veya müşteri atamalarını kısıtlamaz.',
    'The bar counts assigned customers. Set 0 to hide it. This target does not limit connections or assignments.',
    'Индикатор считает назначенных клиентов. Введите 0, чтобы скрыть его. Цель не ограничивает подключения или назначения.',
    'Görkeziji bellenen müşderileri sanaýar. Ýapmak üçin 0 ýazyň. Bu maksat birikmeleri ýa-da müşderi bellemegi çäklendirmeýär.'
  ],
  cardPin:['Kartı sabitle','Pin card','Закрепить карточку','Kartany berkit'],
  cardPinned:['Sabitlendi','Pinned','Закреплено','Berkidildi'],
  cardDefault:['Varsayılan','Default','Основной','Esasy'],
  cardSaved:['Kart güncellendi','Card updated','Карточка обновлена','Karta täzelendi'],
  cardUnlinked:[
    'Bir hesapla eşleşmeyen oturum sayısı · {count}',
    'Sessions without a matching account · {count}',
    'Сеансы без соответствующего аккаунта · {count}',
    'Hasaba gabat gelmeýän sessiýalar · {count}'
  ],
};
const adguardWords = {
  aghPublic: ["AdGuard DNS adreslerini doldur", "Fill in AdGuard DNS addresses", "Подставить адреса AdGuard DNS", "AdGuard DNS salgylaryny doldur"],
  aghPublicHint: [
    "Genel AdGuard DNS, AdGuard’ın filtrelerini kullanır. VPN’in DNS ayarı yalnızca kaydettiğinizde değişir.",
    "Public AdGuard DNS uses AdGuard’s filters. Your VPN DNS settings change only when you save.",
    "Публичный DNS AdGuard использует фильтры AdGuard. Настройки DNS для VPN изменятся только после сохранения.",
    "AdGuard-yň umumy DNS hyzmaty AdGuard süzgüçlerini ulanýar. VPN-iň DNS sazlamasy diňe ýatda saklanyňyzdan soň üýtgeýär."
  ],
};

const monitorWords = {
  retentionTitle:['Süresi dolan profiller','Expired profiles','Истёкшие профили','Möhleti geçen profiller'],
  retentionWhen:['Profili ne zaman silelim?','When should profiles be deleted?','Когда удалять профили?','Profili haçan pozmaly?'],
  retentionManual:['Manuel','Manual','Вручную','El bilen'],
  retentionThree:['3 gün sonra','After 3 days','Через 3 дня','3 günden soň'],
  retentionSeven:['7 gün sonra','After 7 days','Через 7 дней','7 günden soň'],
  retentionInfo:[
    'Süre, aboneliğin bittiği andan sayılır. VPN erişimi uzamaz. Yenilenen ve elle durdurulan hesaplar korunur.',
    'The delay starts at expiry and does not extend VPN access. Renewed and manually paused accounts are kept.',
    'Отсчёт начинается с окончания подписки. Доступ к VPN не продлевается. Продлённые и отключённые вручную профили сохраняются.',
    'Wagt abunanyň gutaran pursadyndan hasaplanýar. VPN möhleti uzalmaýar. Täzelenen we el bilen durzulan hasaplar saklanýar.'],
  retentionStop:[
    'Otomatik silme kapalı. Profiller siz silene kadar listede kalır.',
    'Automatic deletion is off. Profiles stay in the list until you delete them.',
    'Автоудаление отключено. Профили останутся в списке, пока вы их не удалите.',
    'Awtomatiki pozmak öçük. Profiller siz pozýançaňyz sanawda galýar.'],
  retentionCancel:[
    'Otomatik silme duracak. Henüz silinmemiş profiller listede kalacak.',
    'Automatic deletion will stop. All profiles still in the list will be kept.',
    'Автоудаление остановится. Все оставшиеся профили сохранятся.',
    'Awtomatiki pozmak duruzylýar. Sanawdaky galan profiller saklanar.'],
  retentionDue:[
    'Şu an süreyi dolduran profil sayısı {count}. Uygun profiller sonraki kontrollerde çöp kutusuna taşınır. Son 100 kayıt saklanır.',
    '{count} profiles already meet this deadline. Eligible profiles move to the trash during the next checks. The last 100 entries are kept.',
    'Срок ожидания уже истёк у {count} профилей. При следующих проверках подходящие профили попадут в корзину. Хранятся последние 100 записей.',
    'Garaşma möhleti geçen profilleriň sany {count}. Degişli profiller indiki barlaglarda sebede geçiriler. Soňky 100 ýazgy saklanýar.'],
  retentionSaved:['Silme ayarı kaydedildi.','Deletion setting saved.','Настройка удаления сохранена.','Pozmak sazlamasy ýatda saklandy.'],
  retentionChanged:['Ayar veya profil sayısı değişti. Güncel bilgileri kontrol edin.','The setting or profile count changed. Check the latest information.','Настройка или число профилей изменились. Проверьте новые данные.','Sazlama ýa-da profilleriň sany üýtgedi. Täze maglumatlary barlaň.'],
  retentionFailed:['Silme ayarı doğrulanamadı. Paneli yenileyin.','Could not verify the deletion setting. Refresh the panel.','Не удалось подтвердить настройку удаления. Обновите панель.','Pozmak sazlamasy tassyklanmady. Paneli täzeläň.'],
  findSetting:['Ayar ara','Find a setting','Найти настройку','Sazlamany gözle'],
  noSetting:['Eşleşen ayar yok.','No matching settings.','Настройки не найдены.','Gabat gelýän sazlama ýok.'],
  speedTracking:['Hız takibi','Speed monitoring','Мониторинг скорости','Tizlik gözegçiligi'],
  alertSettings:['Bildirimler','Notifications','Уведомления','Habarnamalar'],
  subscriptionSettings:['Abonelik','Subscription','Подписка','Abuna'],
  networkSettings:['Ağ ayarları','Network settings','Настройки сети','Tor sazlamalary'],
  updateSettings:['Güncelleme ve geri alma','Update and rollback','Обновление и откат','Täzelemek we yzyna gaýtarmak'],
  iosRelayTitle:['iPhone tünel videosu','iPhone video over tunnels','Видео на iPhone через туннели','Tunnel arkaly iPhone wideosy'],
  iosRelayHint:[
    'Yalnızca ana sunucudaki yeni iPhone tünel bağlantılarını etkiler. VPN yeniden başlatılmaz. Açık oturumlar ve node’lar değişmez.',
    'Only new iPhone tunnel connections on the main server are affected. The VPN stays running. Existing sessions and nodes are unchanged.',
    'Изменение коснётся только новых подключений iPhone через туннели на основном сервере. VPN не перезапускается. Текущие сеансы и узлы не меняются.',
    'Diňe esasy serwerdäki täze iPhone tunnel birikmelerine täsir edýär. VPN täzeden açylmaýar. Işjeň seanslar we node-lar üýtgemeýär.'
  ],
  iosRelayInstall:['Düzeltmeyi kur','Install fix','Установить исправление','Düzedişi gur'],
  iosRelayRollback:['Düzeltmeyi geri al','Undo fix','Отменить исправление','Düzedişi aýyr'],
  iosRelayConfirm:[
    'Önce mevcut VPN motoru yedeklensin, ardından video düzeltmesi kurulsun mu?',
    'Back up the current VPN worker and install the video fix?',
    'Сохранить резервную копию текущего модуля VPN и установить исправление для видео?',
    'Häzirki VPN modulynyň ätiýaçlyk nusgasyny alyp, wideo düzedişini gurmalymy?'
  ],
  iosRelayRestore:[
    'Mevcut motor yedeklensin ve önceki VPN motoruna dönülsün mü?',
    'Back up the current VPN worker and restore the previous one?',
    'Сохранить резервную копию текущего модуля VPN и вернуться к предыдущему?',
    'Häzirki VPN modulynyň ätiýaçlyk nusgasyny alyp, öňki modula geçmelimi?'
  ],
  iosRelayFailed:['İşlem doğrulanamadı. Durumu yenile.','Could not verify the operation. Refresh the status.','Не удалось подтвердить результат. Обновите статус.','Amaly tassyklap bolmady. Ýagdaýy täzeläň.'],
  advancedSettings:['Gelişmiş','Advanced','Дополнительно','Giňişleýin'],
  totalCustomers59:['Toplam müşteri','Total customers','Всего клиентов','Jemi müşderi'],
  gatewayProblems:['Sorunlu tüneller','Tunnels with issues','Проблемные туннели','Näsaz tuneller'],
  activeRecovery:['Kurtarma','Recovery','Восстановление','Dikeltmek'],
  monitorDevicesAlerts:['Cihaz sınırı uyarıları','Device limit alerts','Оповещения о лимите устройств','Enjam çägi duýduryşlary'],
  monitorDevicesOn:['Cihaz uyarılarını aç','Enable device alerts','Включить уведомления о лимите','Enjam duýduryşlaryny aç'],
  monitorDevicesOff:['Cihaz uyarılarını kapat','Disable device alerts','Отключить уведомления о лимите','Enjam duýduryşlaryny öçür'],
  monitorDevicesHint:[
    'Ana sunucuda iki ölçüm üst üste cihaz sınırına ulaşan hesapların yalnızca sayısı Telegram’a gider. En sık 15 dakikada bir bildirilir.',
    'Telegram receives only the number of accounts at their device limit for two consecutive main server checks, at most once every 15 minutes.',
    'В Telegram отправляется только число аккаунтов, достигших лимита устройств при двух проверках подряд на основном сервере. Не чаще раза в 15 минут.',
    'Esasy serwerde iki yzygiderli barlagda enjam çägine ýeten hasaplaryň diňe sany Telegram arkaly iberilýär. 15 minutda iň köp bir gezek.'
  ],
  monitorDevicesStop:['Cihaz sınırı bildirimleri kapatılacak. Hesap sınırları korunacak.','Device limit alerts will stop. The limits stay in place.','Оповещения о лимите устройств будут отключены. Лимиты останутся в силе.','Enjam çägi duýduryşlary öçüriler. Çäkler saklanar.'],
  monitorDevicesEdited:['Cihaz sınırı uyarıları güncellendi','Device limit alerts updated','Оповещения о лимите устройств обновлены','Enjam çägi duýduryşlary täzelendi'],
  slowdownSilent:['Toplu yavaşlama uyarıları sessizde','Group slowdown alerts muted','Массовые замедления без уведомлений','Köpçülikleýin haýallama duýduryşlary sessiz'],
  monitorOutlook:['Oturum kapasitesi','Session capacity','Ёмкость по сеансам','Sessiýa sygymy'],
  monitorFree:['Boş yer','Free slots','Свободно мест','Boş orun'],
  monitorPeakDay:['24 saatlik zirve','24h peak','Пик за 24 ч','Soňky 24 sagatda iň ýokary'],
  monitorEstimate:['30 dk sonrası','Estimate in 30 min','Прогноз на 30 мин','30 minutdan soň'],
  monitorOccupied:['Doluluk','Occupancy','Занято','Ulanylyşy'],
  monitorSamples:['Son 30 dk ölçümleri','Samples in 30 min','Замеров за 30 мин','Soňky 30 minutdaky ölçegler'],
  monitorLoadNormal:['Normal','Normal','В норме','Kadaly'],
  monitorLoadBusy:['Yoğun','Busy','Высокая нагрузка','Ýük ýokary'],
  monitorLoadCritical:['Kritik','Critical','Критическая нагрузка','Howply dereje'],
  monitorLoadUnknown:['Yeterli veri yok','Not enough data','Недостаточно данных','Maglumat ýeterlik däl'],
  monitorCapacityHint:[
    'Doluluk diğer oturumları da içerir. Sunucu yükü CPU, RAM ve TCP kuyruğunu da hesaba katar. 30 dakika sonrası için tahmin, yeterli ölçüm olduğunda görünür.',
    'Occupancy includes other sessions. Server load also factors in CPU, RAM and the TCP queue. The 30-minute estimate appears once there are enough samples.',
    'Учтены и прочие сеансы. Нагрузка сервера также зависит от ЦП, ОЗУ и очереди TCP. Прогноз на 30 минут появится, когда накопится достаточно данных.',
    'Beýleki sessiýalar hem hasaba alynýar. Serweriň ýükünde CPU, RAM we TCP nobaty hem göz öňünde tutulýar. Ýeterlik ölçeg ýygnalanda 30 minutlyk çaklama görkezilýär.'
  ],
  monitorAccountsAlerts:['Abonelik ve oturum uyarıları','Subscription and session alerts','Оповещения о подписках и сессиях','Abuna we seans duýduryşlary'],
  monitorAccountsOn:['Abonelik uyarılarını aç','Enable subscription alerts','Включить оповещения о подписках','Abuna duýduryşlaryny aç'],
  monitorAccountsOff:['Abonelik uyarılarını kapat','Disable subscription alerts','Отключить оповещения о подписках','Abuna duýduryşlaryny öçür'],
  monitorAccountsHint:[
    'Telegram yedek sohbetine, 24 saat içinde süresi dolacak hesap sayısı günde en fazla bir kez gönderilir. İki kontrolde kapanmayan veya eşleşmeyen oturumlar ve düzelme de bildirilir. Müşteri adı ve notu paylaşılmaz.',
    'The Telegram backup chat gets a count of accounts expiring in 24 hours at most once daily. Unclosed or unmatched sessions and recovery are reported after two checks. No customer names or notes are sent.',
    'В чат резервных копий Telegram не чаще раза в сутки отправляется число подписок, истекающих за 24 часа. О незакрытых или нераспознанных сессиях и восстановлении сообщаем после двух проверок. Без имён и заметок.',
    'Telegram ätiýaçlyk söhbetine 24 sagatda möhleti doljak hasaplaryň sany günde iň köp bir gezek iberilýär. Ýapylmadyk ýa-da gabat gelmeýän seanslar we dikeldiş iki barlagdan soň habar berilýär. Atlar we bellikler iberilmeýär.'
  ],
  monitorAccountsStop:['Yalnız abonelik ve oturum uyarıları kapatılsın mı?','Turn off subscription and session alerts only?','Выключить только уведомления о подписках и сессиях?','Diňe abuna we seans duýduryşlaryny öçürmelimi?'],
  monitorAccountsReset:['Abonelik uyarıları da kapanır.','Subscription alerts will also turn off.','Оповещения о подписках тоже отключатся.','Abuna duýduryşlary hem öçer.'],
  monitorUnclosed:['Kapanmayan veya eşleşmeyen oturumlar','Unclosed or unmatched sessions','Незакрытые или нераспознанные сессии','Ýapylmadyk ýa-da gabat gelmeýän seanslar'],
  monitorExpiring:['24 saat içinde süresi dolacak hesaplar','Accounts expiring in 24 hours','Подписки, истекающие за 24 часа','24 sagatda möhleti doljak hasaplar'],
  monitorReminder:['Hatırlatma','Reminder','Напоминание','Ýatlatma'],
  monitorSpeedAlerts:['Hız düşüşü uyarıları','Speed drop alerts','Оповещения о снижении скорости','Tizligiň peselmegi barada duýduryşlar'],
  monitorSpeedOn:['Hız uyarılarını aç','Enable speed alerts','Включить оповещения о скорости','Tizlik duýduryşlaryny aç'],
  monitorSpeedOff:['Hız uyarılarını kapat','Disable speed alerts','Отключить оповещения о скорости','Tizlik duýduryşlaryny öçür'],
  monitorSpeedRequires:['Önce Telegram bildirimlerini aç.','Enable Telegram notifications first.','Сначала включите уведомления Telegram.','Ilki Telegram habarnamalaryny açyň.'],
  monitorSpeedHint:[
    'Aktif tünelde hız düşüşü sürerse ve paket kaybı veya yüksek TLS gecikmesi görülürse Telegram’a uyarı gider.',
    'Telegram alerts you when a sustained traffic drop on an active tunnel coincides with packet loss or high TLS latency.',
    'Оповещение придёт в Telegram, если на активном туннеле скорость стабильно снижена и есть потери пакетов или высокая задержка TLS.',
    'Işjeň tunelde tizligiň peselmegi dowam edip, paket ýitgisi ýa-da ýokary TLS gijikmesi ýüze çyksa, Telegram arkaly duýduryş iberiler.'
  ],
  monitorSpeedConfirm:[
    'Hız düşüşü ve düzelme bildirimleri kayıtlı Telegram yedek sohbetine gönderilsin mi? Mesajda zaman, tünel alan adı, uyarı durumu, önceki ve güncel toplam hız ile açık oturum sayısı bulunur. Müşteri bilgisi paylaşılmaz.',
    'Send slowdown and recovery notices to the saved Telegram backup chat? Messages include the time, tunnel domain, alert status, previous and current total speeds and active session count. No customer data is shared.',
    'Отправлять уведомления о снижении и восстановлении скорости в чат Telegram для резервных копий? В сообщениях будут время, домен туннеля, статус, прежняя и текущая суммарная скорость и число активных сеансов. Данные клиентов не отправляются.',
    'Tizligiň peselmegi we kadalaşmagy barada habarlary Telegram ätiýaçlyk söhbetdeşligine iberelimi? Habarda wagt, tuneliň domeni, duýduryş ýagdaýy, öňki we häzirki umumy tizlik we işjeň sessiýalaryň sany görkezilýär. Müşderi maglumaty iberilmeýär.'
  ],
  slowdownTraffic:['Toplam tünel hızı','Total tunnel speed','Суммарная скорость туннеля','Tuneliň umumy tizligi'],
  monitorSpeedStop:['Yalnızca hız uyarılarını kapatmak istiyor musun?','Turn off only the speed alerts?','Отключить только оповещения о скорости?','Diňe tizlik duýduryşlaryny öçürelimi?'],
  monitorSpeedReset:[
    'Hız uyarıları da kapanır ve ayrıca açman gerekir.',
    'Speed alerts will also turn off. You will need to re-enable them separately.',
    'Оповещения о скорости тоже отключатся. Их нужно будет включить отдельно.',
    'Tizlik duýduryşlary hem öçer. Olary täzeden aýratyn açmaly.'
  ],
  monitorSpeedDrop:['Tünelde hız düşüşü','Tunnel slowdown','Снижение скорости туннеля','Tunelde tizligiň peselmegi'],
  slowdownTitle:['Müşterilerde toplu yavaşlama','Slowdowns across customers','Замедление у группы клиентов','Müşderilerde köpçülikleýin haýallama'],
  slowdownSuspect:['Toplu yavaşlama şüphesi','Possible group slowdown','Возможное массовое замедление','Köpçülikleýin haýallama ähtimallygy'],
  slowdownActive:['Veri aktaran','Transferring','С трафиком','Trafikli'],
  slowdownEligible:['Karşılaştırılan','Compared','Сравнили','Deňeşdirilen'],
  slowdownSlow:['Yavaşlayan','Slower','Замедлились','Haýallan'],
  slowdownMedian:['Medyan hız','Median speed','Медиана','Mediana tizligi'],
  slowdownBaseline:['Önceki medyan','Prior median','Прежняя медиана','Öňki mediana'],
  slowdownHow:['Yavaşlama nasıl belirlenir?','How are slowdowns detected?','Как выявляется замедление?','Haýallama nähili kesgitlenýär?'],
  slowdownHint:[
    'Aktif hesapların indirme hızını geçmişleriyle karşılaştırır. Bu değerler VPN trafiğini gösterir. Telefonun azami hızını, paket kaybını veya DPI etkisini ölçmez.',
    'Compares active accounts’ download rates with their history. VPN traffic cannot establish a phone’s maximum speed, packet loss or DPI interference.',
    'Скорость загрузки активных аккаунтов сравнивается с прежней. По трафику VPN нельзя определить предельную скорость телефона, потери пакетов или влияние DPI.',
    'Işjeň hasaplaryň göçürip alyş tizligini öňki tizlik bilen deňeşdirýär. VPN trafigi telefonyň iň ýokary tizligini, paket ýitgisini ýa-da DPI täsirini görkezmeýär.'
  ],
  slowdownSchedule:[
    'Gözlemde yalnız bu bildirimler sessiz kalır. Süre dolunca uyarı modu başlar. Süreyi değiştirirsen gözlem yeniden başlar.',
    'Observation silences only these notifications. Alert mode begins when the timer ends. Saving a new duration restarts observation.',
    'При наблюдении отключены только эти уведомления. Когда срок истечёт, включатся оповещения. Изменение срока начнёт отсчёт заново.',
    'Gözegçilikde diňe şu duýduryşlar iberilmeýär. Möhlet gutaranda duýduryş tertibi başlanýar. Möhlet üýtgedilende gözegçilik täzeden başlanýar.'
  ],
  slowdownRule:[
    'Standart ayarda en az üç, hassas ayarda en az iki hesap karşılaştırılır. Önceki hızı en az 1 Mbps olanların en az üçte ikisi 0,60 Mbps altına iner ve hızları en az yarıya düşerse art arda üç ölçümden sonra uyarı verilir.',
    'Standard mode requires at least three eligible accounts, sensitive mode two. An alert requires three consecutive samples in which at least two thirds of accounts previously at 1 Mbps or more fall below 0.60 Mbps and lose at least half their speed.',
    'В обычном режиме нужно минимум три сопоставимых аккаунта, в чувствительном два. Уведомление придёт, если в трёх замерах подряд как минимум у двух третей аккаунтов со скоростью от 1 Мбит/с скорость упадёт как минимум вдвое и ниже 0,60 Мбит/с.',
    'Adaty tertipde azyndan üç, duýgur tertipde azyndan iki hasap deňeşdirilýär. Öňki tizligi azyndan 1 Mbps bolanlaryň azyndan üçden ikisiniň tizligi yzygiderli üç ölçegde 0,60 Mbps-den aşak we azyndan iki esse peselse, duýduryş berilýär.'
  ],
  slowdownHistory:['Tünel geçmişi ve hassasiyet','Tunnel history and sensitivity','История и чувствительность туннеля','Tuneliň taryhy we duýgurlygy'],
  slowdownHourly:['Saatlik medyan hız','Hourly median speed','Медианная скорость по часам','Sagatlyk mediana tizligi'],
  slowdownHourCounts:[
    '{count} hız ölçümü · {eligible} karşılaştırma · {suspects} şüpheli',
    '{count} speed samples · {eligible} comparisons · {suspects} suspect',
    'Замеров скорости — {count} · Сравнений — {eligible} · Подозрительных — {suspects}',
    '{count} tizlik ölçegi · {eligible} deňeşdirme · {suspects} şübheli'
  ],
  slowdownLegend:[
    'Her sütun bir saati gösterir. Turuncu sütunlarda şüpheli ölçüm var. Boş saatlerde hız ölçümü yok. Saatler cihazına göredir.',
    'Each bar covers one hour. Orange marks hours with suspected slowdowns. Gaps mean no speed samples. Times are local to this device.',
    'Каждый столбец соответствует часу. Оранжевый цвет отмечает часы с подозрительными замерами, пробелы означают отсутствие замеров. Время местное.',
    'Her sütün bir sagady görkezýär. Mämişi sütünlerde şübheli ölçegler bar. Boş sagatlarda tizlik ölçegi ýok. Wagt enjamyňa görä görkezilýär.'
  ],
  slowdownRetention:[
    'Ayrıntılar v1.8.58 ile başlar. Burada yalnızca seçili tünelin son 24 saati görünür. Üstteki sayaç tüm tünelleri başlangıçtan itibaren kapsar.',
    'Details start with v1.8.58 and cover the last 24 hours for this tunnel. The counter above includes all tunnels since monitoring started.',
    'Подробности доступны с версии 1.8.58 за последние 24 часа для выбранного туннеля. Счётчик выше охватывает все туннели с начала наблюдения.',
    'Jikme-jik maglumat v1.8.58 bilen başlanýar. Bu ýerde diňe saýlanan tuneliň soňky 24 sagady görkezilýär. Ýokardaky hasaplaýjy başdan bäri ähli tunelleri öz içine alýar.'
  ],
  slowdownSuspects:['Şüpheli ölçümler','Suspect samples','Подозрительные замеры','Şübheli ölçegler'],
  slowdownOlder:['Daha eski','Older','Ранее','Öňküler'],
  slowdownNewer:['Daha yeni','Newer','Позднее','Täzeler'],
  slowdownStandard:['Standart · en az 3 hesap','Standard · minimum 3 accounts','Обычный · от 3 аккаунтов','Adaty · azyndan 3 hasap'],
  slowdownSensitive:['Hassas · en az 2 hesap','Sensitive · minimum 2 accounts','Чувствительный · от 2 аккаунтов','Duýgur · azyndan 2 hasap'],
  slowdownToSensitive:['Hassas moda geç','Use sensitive mode','Повысить чувствительность','Duýgur tertibe geç'],
  slowdownToStandard:['Standart moda geç','Use standard mode','Вернуть обычный режим','Adaty tertibe geç'],
  slowdownSensitivityHint:[
    'Bu tünelde iki uygun hesap yeterli olur. İkisi de yavaşladığında yanlış uyarı riski artabilir.',
    'Two qualifying accounts are enough on this tunnel. When both slow down, false alerts may become more likely.',
    'Для этого туннеля будет достаточно двух подходящих аккаунтов. Если оба замедлятся, возрастёт риск ложных оповещений.',
    'Bu tunelde iki laýyk hasap ýeterlik bolar. Ikisi hem haýallasa, ýalňyş duýduryş töwekgelçiligi artyp biler.'
  ],
  slowdownSensitivityKeep:[
    'Yeni ölçümlerle başlar. Geçmiş ve gözlem süresi korunur.',
    'Uses fresh samples. History and the observation timer are preserved.',
    'Отсчёт начнётся с новых замеров. История и срок наблюдения сохранятся.',
    'Täze ölçeglerden başlanýar. Taryh we gözegçilik möhleti saklanýar.'
  ],
  dnsMissing:['Alan adı bulunamadı','Domain not found','Домен не найден','Domen tapylmady'],
  dnsTemporary:['Geçici DNS çözümleme hatası','Temporary DNS lookup failure','Временная ошибка DNS','Wagtlaýyn DNS ýalňyşlygy'],
  dnsFailure:['DNS çözümleyici hatası','DNS resolver error','Ошибка DNS-резолвера','DNS çözgüdiniň ýalňyşlygy'],
  dnsEmpty:['DNS adres döndürmedi','DNS returned no addresses','DNS не вернул адресов','DNS salgy gaýtarmady'],
  dnsIPv4:['A kaydı beklenen IPv4 adresiyle eşleşmiyor','A record differs from the expected IPv4 address','Запись A не совпадает с ожидаемым IPv4-адресом','A ýazgysy garaşylýan IPv4 salgysyna gabat gelmeýär'],
  dnsIPv6:['Beklenmeyen IPv6 adresi (AAAA kaydı)','Unexpected IPv6 address (AAAA record)','Неожиданный IPv6-адрес (запись AAAA)','Garaşylmadyk IPv6 salgysy (AAAA ýazgysy)'],
  dnsMultiple:['Birden çok IPv4 adresi döndü','Multiple IPv4 addresses returned','Получено несколько IPv4-адресов','Birnäçe IPv4 salgysy gaýtaryldy'],
  slowdownReset:['Toplu yavaşlama takibi de kapanır.','Group slowdown monitoring also stops.','Мониторинг массовых замедлений тоже отключится.','Köpçülikleýin haýallama gözegçiligi hem öçer.'],
  slowdownObserving:['Gözlem modu','Observation mode','Наблюдение','Gözegçilik tertibi'],
  slowdownAlerting:['Uyarı modu','Alert mode','Оповещения','Duýduryş tertibi'],
  slowdownSince:['Başlangıç','Since','Начало','Başlan wagty'],
  slowdownUntil:['Bitiş','Ends','До','Gutaryş'],
  slowdownEnded:['Süre doldu. Durumu yenile.','Time elapsed. Refresh the status.','Срок истёк. Обновите статус.','Möhlet gutardy. Ýagdaýy täzele.'],
  slowdownCounts:['{windows} ölçüm · {suspects} şüpheli','{windows} samples · {suspects} suspect','Замеров — {windows} · подозрительных — {suspects}','{windows} ölçeg · {suspects} şübheli'],
  slowdownDuration:['Gözlem süresi','Observe for','Срок наблюдения','Gözegçilik möhleti'],
  slowdownUnit:['Birim','Unit','Единица','Birlik'],
  slowdownMinutes:['Dakika','Minutes','Минуты','Minut'],
  slowdownHours:['Saat','Hours','Часы','Sagat'],
  slowdownInvalid:['1 ile {max} arasında tam sayı gir.','Enter a whole number from 1 to {max}.','Введите целое число от 1 до {max}.','1 bilen {max} arasynda bitin san giriz.'],
  slowdownStart:['Gözlemi başlat','Start observation','Начать наблюдение','Gözegçiligi başlat'],
  slowdownRestart:['Gözlemi yeniden başlat','Restart observation','Начать отсчёт заново','Gözegçiligi täzeden başlat'],
  slowdownEarly:['Gözlemi bitir ve uyar','End observation and enable alerts','Завершить наблюдение и включить оповещения','Gözegçiligi tamamla we duýduryşlary aç'],
  slowdownNow:['Uyarı modunu aç','Enable alert mode','Включить оповещения','Duýduryş tertibini aç'],
  slowdownOff:['Toplu takibi kapat','Stop group monitoring','Отключить групповой мониторинг','Toparlaýyn gözegçiligi öçür'],
  slowdownConfirm:[
    'Gözlem şimdi başlar ve {duration} sürer. Süre dolunca uyarı modu açılır.',
    'Observation starts now and lasts {duration}. Alert mode follows automatically.',
    'Наблюдение начнётся сейчас на {duration}. Затем автоматически включатся оповещения.',
    'Gözegçilik häzir başlanýar we {duration} dowam edýär. Soňra duýduryş tertibi awtomatik açylýar.'
  ],
  slowdownPrivacy:[
    'Telegram bildirimleri açıksa kayıtlı yedek sohbetine tünel alan adı, önceki ve güncel medyan hız ile yavaşlayan ve karşılaştırılan hesap sayıları gider. Müşteri adı ve IP’si paylaşılmaz.',
    'When Telegram alerts are enabled, the saved backup chat receives the tunnel domain, previous and current median speeds and counts of slower and compared accounts. Names and IP addresses are excluded.',
    'Если уведомления Telegram включены, в чат резервных копий поступят домен туннеля, прежняя и текущая медианная скорость, число замедлившихся и сравниваемых аккаунтов. Без имён и IP-адресов.',
    'Telegram habarnamalary açyk bolsa, ätiýaçlyk söhbetine tuneliň domeni, öňki we häzirki mediana tizligi, haýallan we deňeşdirilen hasaplaryň sany iberilýär. Müşderileriň atlary we IP salgylary iberilmeýär.'
  ],
  slowdownStop:[
    'Yalnız toplu yavaşlama takibi ve bildirimleri durur. Diğer uyarılar ve VPN bağlantıları etkilenmez.',
    'Stops group slowdown monitoring and its notifications only. Other alerts and VPN connections are unaffected.',
    'Отключатся только мониторинг массовых замедлений и его уведомления. Другие оповещения и соединения VPN сохранятся.',
    'Diňe köpçülikleýin haýallama gözegçiligi we onuň duýduryşlary durar. Beýleki duýduryşlara we VPN birikmelerine täsir etmez.'
  ],
  panelSync:['Tünel raporları gecikti','Delayed tunnel reports','Задержка отчётов туннелей','Tunel hasabatlary gijä galdy'],
  panelWeb:['Panel erişimi','Panel access','Доступ к панели','Panel elýeterliligi'],
  panelWatchTitle:['Paneli otomatik kurtarma','Automatic panel recovery','Автовосстановление панели','Paneli awtomatik dikeltmek'],
  panelWatchOn:['Panel kurtarmayı aç','Enable panel recovery','Включить восстановление панели','Paneliň dikeldilmegini aç'],
  panelWatchOff:['Panel kurtarmayı kapat','Disable panel recovery','Отключить восстановление панели','Paneliň dikeldilmegini öçür'],
  panelWatchHint:[
    'Art arda üç yerel zaman aşımı ek kontrolde doğrulanırsa yalnız panelin web servisi saatte en fazla bir kez yenilenebilir. Panel kısa süre erişilemez olabilir. VPN yeniden başlatılmaz.',
    'If another local check confirms three consecutive timeouts, only the panel web service may reload, at most once per hour. Access may pause briefly. The VPN is never restarted by this setting.',
    'После трёх тайм-аутов подряд и повторной локальной проверки может перезагрузиться только веб-служба панели, не чаще раза в час. Возможен краткий перерыв в доступе к панели. VPN не перезапускается.',
    'Yzygiderli üç ýerli barlagyň wagty gutaryp, goşmaça barlag muny tassyklasa, diňe paneliň web hyzmaty sagatda iň köp bir gezek täzelenip biler. Panel gysga wagt elýetersiz bolup biler. VPN täzeden işledilmeýär.'
  ],
  panelWatchStop:['Panelin otomatik kurtarması kapatılsın mı?','Turn off automatic panel recovery?','Отключить автовосстановление панели?','Paneliň awtomatik dikeldilmegini öçürmelimi?'],
  panelTimeout:['Yanıt gecikti','Timed out','Тайм-аут','Wagty gutardy'],
  panelRefused:['Bağlantı reddedildi','Connection refused','В соединении отказано','Birikme ret edildi'],
  panelHTTP:['HTTP hatası','HTTP error','Ошибка HTTP','HTTP ýalňyşlygy'],
  panelTLS:['TLS hatası','TLS error','Ошибка TLS','TLS ýalňyşlygy'],
  panelReloaded:['Panel yenileme komutu gönderildi','Panel reload requested','Отправлена команда перезагрузки панели','Paneli täzelemek buýrugy iberildi'],
  panelFailed:['Panel yenilenemedi','Panel reload failed','Не удалось перезагрузить панель','Panel täzelenmedi'],
  panelDeferred:['İşlem ertelendi','Recovery deferred','Восстановление отложено','Dikeldiş yza süýşürildi'],
  monitorToday:['Bugün','Today','Сегодня','Şu gün'],
  monitorMonth:['Bu ay','This month','В этом месяце','Şu aý'],
  monitorMeasured:['Ölçülen süre','Time measured','Время замеров','Ölçenen wagt'],
  monitorVolumeHint:[
    'Günlük ve aylık GB toplamları UTC’ye göre hesaplanır. Yalnız ölçülen sürelerdeki indirme ve yüklemeyi içerir. Sağlayıcının faturası farklı olabilir.',
    'Daily and monthly GB totals use UTC. They include downloads and uploads during measured intervals only. Provider billing may differ.',
    'Объёмы за день и месяц в ГБ рассчитываются по UTC. Учтён входящий и исходящий трафик только за время замеров. У провайдера цифры могут отличаться.',
    'Gündelik we aýlyk GB jemi UTC boýunça hasaplanýar. Diňe ölçenen döwürdäki alnan we iberilen maglumatlar hasaba alynýar. Prowaýderiň hasaby tapawutlanyp biler.'
  ],
  monitorVerifyNote:[
    'Panel her yeni şifreli yedeği yerel olarak doğrular. Telegram’a gönderim sonucu ayrı kaydedilir.',
    'The panel checks each new encrypted backup locally. Telegram delivery is recorded separately.',
    'Панель локально проверяет каждую новую зашифрованную копию. Результат отправки в Telegram фиксируется отдельно.',
    'Panel her täze şifrlenen nusgany ýerinde barlaýar. Telegram-a iberilişiniň netijesi aýratyn ýazylýar.'
  ],
  monitorPreviousCopy:['Önceki sağlam kopya','Previous verified copy','Предыдущая проверенная копия','Öňki barlanan nusga'],
  monitorSlowCount:['Geciken veya başarısız','Slow or failed','Медленных или неудачных','Haýal ýa-da şowsuz'],
  monitorTlsPeak:['En uzun başarılı kontrol','Slowest successful check','Самая долгая успешная проверка','Iň uzak üstünlikli barlag'],
  monitorLastDelay:['Son sorun','Last issue','Последний сбой','Soňky näsazlyk'],
  monitorPossible:['Olası neden','Possible cause','Возможная причина','Mümkin bolan sebäp'],
  monitorDelayUnknown:['Neden belirlenemedi','Cause undetermined','Причина не установлена','Sebäp anyklanmady'],
  monitorDelayRetry:['İlk denemede yanıt alınamadı','No reply on the first attempt','На первую попытку ответа нет','Ilkinji synanyşykda jogap gelmedi'],
  monitorDelayQueue:['TCP kuyruğunda bekleme','TCP queue buildup','Очередь TCP','TCP nobatynda garaşylýar'],
  monitorDelayCapacity:['Oturum sınırına yaklaşıldı','Session count near the limit','Число сеансов близко к лимиту','Sessiýa çägine ýakyn'],
  monitorDelayLoad:['Sunucu yükü yüksek','High server load','Высокая нагрузка на сервер','Serweriň ýüki ýokary'],
  monitorDelayLocal:['Ana sunucunun TLS yanıtı','TLS response on the main server','Ответ TLS основного сервера','Esasy serweriň TLS jogaby'],
  monitorDelayExternal:['Dış bağlantı yolu','External network path','Внешний сетевой маршрут','Daşarky ulgam ýoly'],
  monitorDelayCert:['TLS sertifika kontrolü','TLS certificate check','Проверка сертификата TLS','TLS şahadatnamasynyň barlagy'],
  monitorDelayDns:['DNS çözümlemesi','DNS resolution','Разрешение DNS','DNS çözgüdi'],
  monitorDelayWg:['WireGuard bağlantısı','WireGuard connection','Соединение WireGuard','WireGuard birikmesi'],
  monitorDelayLoss:['Tünelde paket kaybı','Packet loss on the tunnel','Потери пакетов в туннеле','Tunelde paket ýitgisi'],
  monitorDelayMultiple:['Birden çok giriş aynı anda etkilendi','Several gateways affected at once','Сбой на нескольких шлюзах одновременно','Birnäçe girişde bir wagtda näsazlyk ýüze çykdy'],
  recentDisconnects:['Bağlantı kesintileri','Disconnect history','История отключений','Birikmäniň kesilmegi'],
  disconnectScope:[
    'Ana sunucuda son 7 günde kapanan en son 5 oturum',
    'Up to 5 recent session endings on the main server in the last 7 days',
    'До 5 последних завершений сеансов на основном сервере за 7 дней',
    'Esasy serwerde soňky 7 günde tamamlanan iň soňky 5 sessiýa'
  ],
  disconnectMissing:['Kapanış kaydı alınamadı.','Disconnect history unavailable.','Не удалось получить историю отключений.','Birikme taryhyny almak başartmady.'],
  disconnectNone:['Henüz kapanış kaydı yok.','No disconnects recorded yet.','Пока нет записей об отключении.','Heniz üzülme ýazgysy ýok.'],
  disconnectUser:['İstemci oturumu kapattı','Client ended the session','Сеанс завершён клиентом','Sessiýany müşderi ýapdy'],
  disconnectNetwork:['İstemci yanıt vermedi (DPD)','Client stopped responding (DPD)','Клиент перестал отвечать (DPD)','Müşderi jogap bermedi (DPD)'],
  disconnectIdle:['İşlem yapılmadığı için kapandı','Idle timeout','Тайм-аут бездействия','Hereketsizlik sebäpli ýapyldy'],
  disconnectTimeout:['Oturum süresi doldu','Session time limit reached','Время сеанса истекло','Sessiýanyň möhleti gutardy'],
  disconnectError:['Oturum hatası','Session error','Ошибка сеанса','Sessiýa ýalňyşlygy'],
  disconnectReconnect:['Geçici kesinti · AnyConnect','Temporary disconnect · AnyConnect','Временное отключение · AnyConnect','Wagtlaýyn kesildi · AnyConnect'],
  ocservVersion:['Komut satırındaki ocserv','Command-line ocserv','ocserv в командной строке','Buýruk setirindäki ocserv'],
  disconnectShutdown:['Sunucu bağlantıyı kapattı','Server closed the connection','Сервер закрыл соединение','Serwer birikmäni ýapdy'],
  sessionDuration:['Oturum süresi','Session duration','Длительность сеанса','Sessiýanyň dowamlylygy'],
  elapsedSeconds:['{seconds} sn','{seconds} s','{seconds} с','{seconds} sek'],
  monitorTitle:['VPN sağlık takibi','VPN health','Состояние VPN','VPN ýagdaýy'],
  monitorWindow:['Son 24 saat','Last 24 hours','Последние 24 часа','Soňky 24 sagat'],
  monitorWeek:['Son 7 gün','Last 7 days','Последние 7 дней','Soňky 7 gün'],
  monitorHint:[
    'Ana sunucu tünel girişlerini otomatik kontrol eder. Sorunlu giriş ancak kontrol başarılı olunca yeniden müşteri atamasına açılır.',
    'The main server checks gateways automatically. A failed gateway accepts new assignments again only after a successful check.',
    'Основной сервер автоматически проверяет шлюзы. После сбоя шлюз снова доступен для назначения только после успешной проверки.',
    'Esasy serwer girişleri awtomatik barlaýar. Näsaz giriş diňe üstünlikli barlagdan soň täze müşderileri kabul edýär.'
  ],
  monitorTrafficHint:[
    'Hızlar tüneldeki toplam trafiği gösterir. ICMP kaybı ana sunucu ile giriş arasındadır. Telefonun hızını ve paket kaybını ayrıca ölç.',
    'Rates show total traffic through each tunnel. ICMP loss covers the link between the main server and the gateway. Measure phone speed and loss separately.',
    'Скорость отражает суммарный трафик туннеля. Потери ICMP измеряются между основным сервером и шлюзом. Скорость и потери на телефоне измеряйте отдельно.',
    'Tizlik tuneliň umumy trafigini görkezýär. ICMP ýitgisi esasy serwer bilen girişiň arasynda ölçelýär. Telefonyň tizligini we paket ýitgisini aýratyn ölçäň.'
  ],
  monitorPerformance:['Saatlik performans','Hourly performance','Показатели по часам','Sagatlyk görkezijiler'],
  monitorMetric:['Ölçüm','Metric','Показатель','Ölçeg'],
  monitorTLS:['TCP/TLS süresi','TCP/TLS time','Время TCP/TLS','TCP/TLS wagty'],
  monitorPeak:['En yüksek','Peak','Максимум','Iň ýokary'],
  monitorHour:['Saati seç','Select hour','Выберите час','Sagady saýla'],
  monitorGap:['Ölçüm yok','No sample','Нет замера','Ölçeg ýok'],
  monitorChartHint:[
    'Saatler cihazına göredir. Süre, hız ve kayıp saatlik ortalamadır. Boş saatlerde ölçüm yoktur.',
    'Times are local to this device. Duration, traffic rates and loss are hourly averages. Gaps indicate missing samples.',
    'Время местное для устройства. Длительность, скорость и потери усреднены за час. Пробелы означают отсутствие замеров.',
    'Wagt enjamyň ýerli wagtydyr. Dowamlylyk, tizlik we ýitgi sagatlyk ortaça bahalardyr. Boş ýerlerde ölçeg ýok.'
  ],
  monitorTest:['Test mesajı gönder','Send test message','Отправить тест','Synag habaryny iber'],
  monitorTestConfirm:[
    'Telegram yedekleri için kayıtlı sohbete bir test mesajı gönderilsin mi? Müşteri bilgisi veya yedek dosyası gönderilmez.',
    'Send a test message to the Telegram backup chat? No customer details or backup files will be sent.',
    'Отправить тестовое сообщение в чат резервных копий Telegram? Данные клиентов и файлы копий не отправляются.',
    'Telegram ätiýaçlyk nusgalarynyň söhbetdeşligine synag habaryny iberelimi? Müşderi maglumaty we ätiýaçlyk faýly iberilmez.'
  ],
  monitorTestOk:['Telegram test mesajını kabul etti','Telegram accepted the test message','Telegram принял тестовое сообщение','Telegram synag habaryny kabul etdi'],
  monitorTestFailed:['Test mesajı gönderilemedi','Test message failed','Не удалось отправить тестовое сообщение','Synag habary iberilmedi'],
  health_cooldown:['Tekrar denemeden önce 60 saniye bekle.','Wait 60 seconds before retrying.','Подождите 60 секунд перед повтором.','Gaýtadan synanyşmazdan öň 60 sekunt garaşyň.'],
  monitorRecovery:['Otomatik kurtarma','Automatic recovery','Автовосстановление','Awtomatik dikeltmek'],
  monitorRecoveryOn:['Kurtarmayı aç','Enable recovery','Включить восстановление','Dikeltmegi aç'],
  monitorRecoveryOff:['Kurtarmayı kapat','Disable recovery','Отключить восстановление','Dikeltmegi öçür'],
  monitorRecoveryHint:[
    'En az iki yönetilen giriş gerekir. Tüm girişlerde hem dış hem yerel TLS kontrolü art arda üç kez zaman aşımına uğrarsa ve açık oturum olmadığı doğrulanırsa ana VPN servisi yeniden başlatılabilir.',
    'Requires at least two managed gateways. The main VPN service can restart if external and local TLS checks time out three times in a row on every gateway and zero open sessions are confirmed.',
    'Нужно минимум два управляемых шлюза. Служба VPN может перезапуститься, если на всех шлюзах трижды подряд истекло время внешней и локальной проверки TLS и подтверждено отсутствие открытых сеансов.',
    'Azyndan iki dolandyrylýan giriş gerek. Ähli girişlerde daşarky we ýerli TLS barlaglary yzly-yzyna üç gezek wagt çäginden geçse we açyk sessiýanyň ýokdugy tassyklansa, esasy VPN hyzmaty täzeden başlap biler.'
  ],
  monitorRecoveryLimit:[
    'Her arızada bir kez, saatte en fazla bir kez denenir. Yeniden başlatma sırasında tüm tünellerde yeni bağlantılar kısa süre bekleyebilir.',
    'One attempt per incident, at most once an hour. New connections across all tunnels may be delayed briefly during restart.',
    'Одна попытка на сбой, не чаще раза в час. Перезапуск может ненадолго задержать новые подключения во всех туннелях.',
    'Her näsazlyk üçin bir synanyşyk, sagatda iň köp bir gezek. Täzeden başlanda ähli tunellerdäki täze birikmeler gysga wagtlap gijigip biler.'
  ],
  monitorRecoveryStop:[
    'Otomatik yeniden başlatma kapatılsın mı? Sağlık takibi ve bildirim ayarları korunur.',
    'Disable automatic restarts? Monitoring and alert settings stay unchanged.',
    'Отключить автоматический перезапуск? Мониторинг и настройки оповещений сохранятся.',
    'Awtomatik täzeden başlatmak öçürilsinmi? Gözegçilik we habarnama sazlamalary saklanar.'
  ],
  monitorRestarted:['Servis yeniden başlatıldı','Service restarted','Служба перезапущена','Hyzmat täzeden başlady'],
  monitorRecoverPending:['Kurtarma bekliyor','Recovery pending','Ожидает восстановления','Dikeltmäge garaşylýar'],
  monitorRecoverFailed:['Kurtarma başarısız','Recovery failed','Сбой восстановления','Dikeltmek başa barmady'],
  monitorBlocked:['Kurtarma koşulları sağlanmadı','Recovery conditions not met','Условия восстановления не выполнены','Dikeltmek şertleri ýerine ýetmedi'],
  monitorStandby:['Yedek ana sunucu hazırlığı','Standby server preparation','Подготовка резервного сервера','Ätiýaçlyk serwer taýýarlygy'],
  monitorVerify:['Son yerel yedeği doğrula','Verify latest local backup','Проверить последнюю локальную копию','Soňky ýerli nusgany barla'],
  monitorVerifyConfirm:[
    'Bu sunucudaki son şifreli yedek doğrulanırsa yerel kurtarma kopyası olarak hazırlanır. Geri yükleme başlamaz, VPN ayarları değişmez ve dosya başka sunucuya gönderilmez.',
    'If verification succeeds, the latest encrypted backup on this server will be staged locally for recovery. No restore, VPN changes or transfer to another server will occur.',
    'После успешной проверки последняя зашифрованная копия на этом сервере будет подготовлена для локального восстановления. Файл не отправляется на другой сервер, восстановление не запускается, настройки VPN не меняются.',
    'Barlag üstünlikli bolsa, bu serwerdäki soňky şifrlenen nusga ýerli dikeldiş üçin taýýarlanar. Dikeltmek başlamaz, VPN sazlamalary üýtgemez we faýl başga serwere iberilmez.'
  ],
  monitorVerifyOk:['Yedek doğrulandı','Backup verified','Копия проверена','Nusga barlandy'],
  monitorVerifyFailed:[
    'Yerel yedek bulunamadı veya doğrulanamadı.',
    'Local backup missing or verification failed.',
    'Локальная копия не найдена или не прошла проверку.',
    'Ýerli nusga tapylmady ýa-da barlagdan geçmedi.'
  ],
  monitorCreated:['Kurtarma kopyasının tarihi','Recovery copy created','Дата копии для восстановления','Dikeldiş nusgasynyň senesi'],
  monitorArmed:[
    'Bu sunucuda doğrulanmış şifreli kopya hazır. Devreye alınmadı.',
    'A verified encrypted copy is staged on this server. It has not been activated.',
    'На этом сервере подготовлена проверенная зашифрованная копия. Она не активирована.',
    'Bu serwerde barlanan şifrlenen nusga taýýar. Ol heniz işjeňleşdirilmedi.'
  ],
  monitorUnarmed:[
    'Bu sunucuda geçiş için hazırlanmış kopya yok.',
    'No copy staged for failover on this server.',
    'На этом сервере нет подготовленной копии для переключения.',
    'Bu serwerde geçiş üçin taýýarlanan nusga ýok.'
  ],
  monitorStandbyHint:[
    'Şifreli yedeği ve parolasını sunucudan ayrı sakla. Yedek sunucuya geçiş için ayrı bir VPS ve yönetici müdahalesi gerekir.',
    'Keep the encrypted backup and its passphrase off this server. Failover requires a separate VPS and manual action by an administrator.',
    'Храните зашифрованную копию и её пароль вне сервера. Для переключения нужны отдельный VPS и действия администратора.',
    'Şifrlenen nusgany we parolyny serwerden aýratyn saklaň. Geçiş üçin aýratyn VPS we dolandyryjynyň gatnaşmagy gerek.'
  ],
  monitorGuide:['Geçiş kılavuzu ↗','Failover guide ↗','Как перейти на резерв ↗','Geçiş gollanmasy ↗'],
  monitorLatest:['Son ölçüm','Last sample','Последний замер','Soňky ölçeg'],
  monitorWaiting:['Henüz ölçüm yok','No samples yet','Замеров пока нет','Entek ölçeg ýok'],
  monitorStale:['Ölçüm güncel değil','Sample out of date','Замер устарел','Ölçeg köneldi'],
  monitorQueue:['TCP kuyruğu','TCP queue','Очередь TCP','TCP nobaty'],
  monitorSessions:['Bağlı / sınır','Connected / limit','Подключено / лимит','Birikdirilen / çäk'],
  monitorOther:['Diğer oturumlar','Other sessions','Прочие сеансы','Beýleki sessiýalar'],
  monitorAlerts:['Açık uyarılar','Open alerts','Активные оповещения','Açyk duýduryşlar'],
  monitorGateways:['Tünel girişleri','Gateways','Шлюзы','Tunel girişleri'],
  monitorEvents:['Uyarı geçmişi','Alert history','История оповещений','Duýduryşlaryň taryhy'],
  monitorNoEvents:['Bu dönemde kayıtlı uyarı yok','No alerts recorded in this period','За этот период нет записанных оповещений','Bu döwürde duýduryş ýazylmady'],
  monitorMore:['Daha fazla göster','Show more','Показать ещё','Has köp görkez'],
  monitorOpen:['Uyarı başladı','Alert opened','Начало','Duýduryş başlandy'],
  monitorObserved:['İlk belirti','First sign','Первый признак','Ilkinji alamat'],
  monitorResolved:['Düzeldi','Resolved','Устранено','Düzedildi'],
  monitorGateway:['Girişe erişim','Gateway access','Доступ к шлюзу','Giriş elýeterliligi'],
  monitorLatency:['Bağlantı gecikmesi','Connection delay','Задержка подключения','Birikme gijikmesi'],
  monitorCertificate:['Sertifika süresi','Certificate expiry','Срок сертификата','Şahadatnamanyň möhleti'],
  monitorService:['VPN servisi','VPN service','Служба VPN','VPN hyzmaty'],
  monitorCapacity:['Oturum sınırı','Session limit','Лимит сеансов','Sessiýa çägi'],
  monitorChecks:['Kontrol','Checks','Проверки','Barlaglar'],
  monitorFailures:['Başarısız','Failed','Ошибки','Şowsuz'],
  monitorAttempts:['Deneme','Attempts','Попытки','Synanyşyklar'],
  monitorValidUntil:['Sertifika bitişi','Certificate expires','Сертификат истекает','Şahadatnamanyň gutarýan wagty'],
  monitorTelegram:['Telegram bildirimleri','Telegram notifications','Уведомления Telegram','Telegram habarnamalary'],
  monitorEnable:['Bildirimleri aç','Enable alerts','Включить уведомления','Habarnamalary aç'],
  monitorDisable:['Bildirimleri kapat','Disable alerts','Выключить уведомления','Habarnamalary öçür'],
  monitorOn:['Açık','On','Включены','Açyk'],
  monitorOff:['Kapalı','Off','Выключены','Öçük'],
  monitorSent:['Son bildirim gönderildi','Last notification sent','Последнее уведомление отправлено','Soňky habarnama iberildi'],
  monitorPending:['Gönderim bekliyor','Delivery pending','Ожидает отправки','Iberilmegine garaşylýar'],
  monitorFailed:['Son bildirim gönderilemedi','Last notification failed','Последнее уведомление не отправлено','Soňky habarnama iberilmedi'],
  monitorConfirm:[
    'Uyarılar ve düzelme bildirimleri Telegram yedekleri için kayıtlı sohbete gönderilir. Mesajlar etkilenen alan adını ve uyarı türünü içerir. Müşteri bilgisi paylaşılmaz. Bu işlem VPN’i yeniden başlatmaz.',
    'Alerts and recovery notices go to the chat configured for Telegram backups. Messages include the affected domain and alert type. No customer data is shared. Turning on alerts does not restart the VPN.',
    'Оповещения о сбоях и восстановлении будут отправлены в чат резервных копий Telegram. В сообщении указываются домен и тип оповещения. Данные клиентов не передаются. Включение оповещений не перезапускает VPN.',
    'Duýduryşlar we düzelme habarlary Telegram ätiýaçlyk nusgalary üçin saýlanan söhbetdeşlige iberiler. Habarda degişli domen we duýduryşyň görnüşi görkeziler. Müşderi maglumaty paýlaşylmaz. Habarnamalary açmak VPN-i täzeden başlatmaýar.'
  ],
  monitorStop:[
    'VPN takibi ve yedekleme devam eder. Telegram’a yeni VPN uyarıları ve düzelme bildirimleri gönderilmez.',
    'Monitoring and backups keep their settings. New VPN alerts and recovery notices will no longer go to Telegram.',
    'Настройки мониторинга и резервирования сохранятся. Новые уведомления о сбоях и восстановлении VPN отправляться не будут.',
    'Gözegçilik we ätiýaçlyk nusgalarynyň sazlamalary saklanar. Täze VPN duýduryşlary we düzelme habarlary Telegram arkaly iberilmez.'
  ],
  health_telegram_required:['Önce Telegram yedeklerinde bot ve sohbeti ayarla.','Set up a bot and chat in Telegram backups first.','Сначала настройте бота и чат в разделе резервных копий Telegram.','Ilki Telegram ätiýaçlyk nusgalary üçin bot we söhbetdeşlik saýla.'],
  health_unavailable:['Durum alınamadı. Yenile ve tekrar kontrol et.','Status unavailable. Refresh to check again.','Данные недоступны. Обновите для повторной проверки.','Ýagdaý alynmady. Täzeläp barla.'],
  health_invalid:['Ayar doğrulanamadı. Durumu yenile.','Setting not confirmed. Refresh the status.','Настройка не подтверждена. Обновите статус.','Sazlama tassyklanmady. Ýagdaýy täzele.']
};
const managedNodeWords = {
  fleetTitle:['Güncellemeler ve kapasite','Updates and capacity','Обновления и ёмкость','Täzelenmeler we sygym'],
  fleetCount:['{total} node · {ready} güncellenebilir','{total} nodes · {ready} can update','Узлов {total} · можно обновить {ready}','{total} node · {ready} sanyny täzeläp bolýar'],
  fleetSlots:['Kullanılan / sınır','Used / limit','Занято / лимит','Ulanylýan / çäk'],
  fleetReserve:['Tahmini boş oturum','Est. free sessions','Оценка свободных сеансов','Takmynan boş sessiýa'],
  fleetInput:['Ölçüm bekleniyor','Awaiting samples','Ожидание замеров','Ölçeglere garaşylýar'],
  fleetAt:['Zirve {peak} · {count} ölçüm','{count} samples · peak {peak}','Замеров {count} · пик {peak}','{count} ölçeg · iň köp {peak}'],
  fleetIntro:['Node sınırı, istemci sınırı ile dağıtılabilir IPv4 sayısının küçüğüdür. Son ölçümdeki boş yer ile son 6 dakikanın zirvesine göre kalan pay ayrı gösterilir. Zirve tahmini için en az 2 dakikada 3 ölçüm gerekir. Havuz bilinmiyorsa boş yer gösterilmez.',
    'Node capacity is the lower of the client limit and usable IPv4 addresses. Free slots at the last sample are separate from headroom at the six-minute peak. The peak estimate needs three samples spanning two minutes. Free slots require a known pool.',
    'Ёмкость узла ограничена числом клиентов и доступных IPv4-адресов. Свободные места на момент замера и запас при пиковой нагрузке за 6 минут показаны отдельно. Для оценки нужны 3 замера за период от 2 минут. Без данных о пуле свободные места не указаны.',
    'Noduň sygymy müşderi çägi bilen paýlap bolýan IPv4 salgylarynyň sanynyň kiçisine deňdir. Soňky ölçegdäki boş ýer we soňky 6 minutdaky iň ýokary ulanyşdan galan ýer aýratyn görkezilýär. Çaklama üçin azyndan 2 minutda 3 ölçeg gerek. Salgy toplumy näbelli bolsa boş ýer görkezilmeýär.'],
  nodeConfigured:['İstemci sınırı','Client limit','Лимит клиентов','Müşderi çägi'],
  nodePool:['Dağıtılabilir IPv4','Usable IPv4 addresses','Доступные IPv4-адреса','Paýlap bolýan IPv4 salgylary'],
  nodePoolUnknown:['IPv4 havuzu bilinmiyor','IPv4 pool unknown','Пул IPv4 неизвестен','IPv4 salgylary näbelli'],
  nodeFreeNow:['Boş · son ölçüm','Free at last sample','Свободно при замере','Soňky ölçegde boş'],
  nodePeakFree:['Zirvede kalan pay','Headroom at peak','Запас при пике','Iň ýokary ulanyşda galan ýer'],
  nodeTheoretical:['Teorik fark · havuz bilinmiyor','Theoretical only · pool unknown','Расчёт без данных о пуле','Nazary tapawut · salgy toplumy näbelli'],
  nodeTcpCheck:['VPN TCP dinleyicisi','VPN TCP listener','TCP-порт VPN','VPN TCP diňleýjisi'],
  nodeOnlyTcp:['Yalnız TCP','TCP only','Только TCP','Diňe TCP'],
  nodeUnknownPorts:['TCP/UDP doğrulanamadı','TCP/UDP unconfirmed','TCP/UDP не подтверждены','TCP/UDP tassyklanmady'],
  nodeLimitedReport:['Eski ajan · eksik ölçüm','Older agent · partial report','Старый агент · неполные данные','Köne agent · doly däl maglumat'],
  nodeReportHelp:[
    'Eksik TCP/UDP veya IPv4 havuzu bilgisi tek başına kesinti göstermez. Ayrıntılar için node yönetim ajanını güncelle.',
    'Missing TCP/UDP or IPv4 pool data alone does not indicate an outage. Update the node management agent for more details.',
    'Отсутствие данных о TCP/UDP или пуле IPv4 само по себе не означает сбой. Обновите агент управления узлом для получения подробностей.',
    'TCP/UDP ýa-da IPv4 salgylary barada maglumatyň ýetmezçiligi özbaşyna näsazlygy aňlatmaýar. Jikme-jik maglumat üçin noduň dolandyryş agentini täzele.'
  ],
  nodePreviousUpdate:['Önceki işlem','Previous update','Предыдущее обновление','Öňki täzelenme'],
  nodeRemovalUnavailable:['Silme kapalı. Nedeni için node ayarlarını aç.','Removal unavailable. See node settings for details.','Удаление недоступно. Причина указана в настройках узла.','Pozmak mümkin däl. Sebäbini noduň sazlamalarynda gör.'],
  nodeLoginForm:['Kullanıcı adı ve parola','Username and password','Логин и пароль','Ulanyjy ady we parol'],
  nodeSplitForm:['İki ayrı adım','Two separate steps','В два этапа','Iki aýratyn ädim'],
  nodeSingleForm:['Cisco ve OpenConnect tek form','Cisco and OpenConnect use one form','Cisco и OpenConnect используют одну форму','Cisco we OpenConnect bir görnüşi ulanýar'],
  nodeOneSplit:['OneConnect iki adım','OneConnect uses two steps','В OneConnect два этапа','OneConnect iki ädim ulanýar'],
  fleetPanel:['Ana sunucu','Main server','Основной сервер','Esasy serwer'],
  fleetBusy:['Başka işlem sürüyor','Another change is in progress','Выполняется другое действие','Başga amal dowam edýär'],
  fleetFind:['Node adı veya adresi','Node name or address','Имя или адрес узла','Node ady ýa-da salgysy'],
  fleetPending:['Yalnız güncelleme gerekenler','Only outdated agents','Только устаревшие агенты','Diňe köne agentler'],
  fleetMissing:['Sürüm bilinmiyor','Unknown version','Версия неизвестна','Wersiýa näbelli'],
  fleetBatch:['Güncellenecek node’ları seç','Choose agents to update','Выбрать агенты для обновления','Täzelenjek nodelary saýla'],
  vpnEngine:['Çalışan ocserv','Running ocserv','Запущенный ocserv','Işleýän ocserv'],
  mainEngine:['Ana sunucu','Main server','Основной сервер','Esasy serwer'],
  engineFiles:['VPN motoru dosyaları','VPN engine files','Файлы VPN-сервера','VPN hereketlendirijisiniň faýllary'],
  engineSame:['Dosyalar eşleşiyor','Files match','Файлы совпадают','Faýllar gabat gelýär'],
  engineDifferent:['Dosyalar farklı','Files differ','Файлы различаются','Faýllar tapawutlanýar'],
  engineUnknown:['Karşılaştırma yapılamadı','Comparison unavailable','Сравнение недоступно','Deňeşdirmek mümkin däl'],
  engineSystem:['Sistem paketi','System package','Системный пакет','Ulgam paketi'],
  engineStock:['Standart','Stock','Стандартная сборка','Standart'],
  engineAlign:['VPN motorunu eşitle','Match VPN engine','Синхронизировать VPN-сервер','VPN hereketlendirijisini deňle'],
  engineLogin:['Tek giriş formunu etkinleştir','Enable a single sign-in form','Включить единую форму входа','Bir giriş görnüşini işjeňleşdir'],
  engineLoginHint:[
    'Bu sürüm kullanıcı adı ve parolayı ayrı sorabilir. Yeni sürüm destekleyen uygulamalara iki alanı birlikte gönderir. OneConnect ayrı sormaya devam eder.',
    'This version may ask for the username and password separately. The new build sends both fields together to supported apps. OneConnect keeps separate prompts.',
    'Эта версия может запрашивать имя и пароль отдельно. Новая сборка отправляет оба поля вместе в совместимые приложения. В OneConnect останутся два запроса.',
    'Bu wersiýa ulanyjy adyny we paroly aýratyn sorap biler. Täze wersiýa goldaýan programmalara iki meýdany bilelikde iberýär. OneConnect olary aýratyn soraýar.'],
  engineLoginConfirm:[
    'Tek giriş formu için yalnız bu node’a ocserv {build} kurulsun mu? OneConnect ayrı sormaya devam eder. Geçiş yalnızca açık oturum yokken yapılır. Yeni girişler kısa süre bekleyebilir.',
    'Install ocserv {build} on this node only for a single sign-in form? OneConnect keeps separate prompts. Switching requires an idle node. New logins may pause briefly.',
    'Установить ocserv {build} только на этот узел для единой формы входа? В OneConnect останутся два запроса. Переход возможен только без активных сеансов. Новые входы могут ненадолго задержаться.',
    'Bir giriş görnüşi üçin diňe şu noda ocserv {build} gurnalsynmy? OneConnect aýratyn soramagy dowam eder. Diňe işjeň sessiýa ýok wagty geçiler. Täze girişler biraz garaşyp biler.'],
  engineVideo:['Mobil videoyu iyileştir','Improve mobile video','Улучшить мобильное видео','Mobil wideony gowulandyr'],
  nodeVideoGaps:['Olası akış duraklamaları','Possible stream pauses','Возможные паузы потока','Mümkin bolan akym bökdençlikleri'],
  nodeVideoSummary:[
    'Son {seconds} sn içinde {events} belirti · Son ölçümde {active}/{links} bağlantı',
    '{events} signals in {seconds} s · {active}/{links} connections at last sample',
    'За {seconds} с признаков паузы — {events} · На последнем замере {active}/{links} подключений',
    'Soňky {seconds} sekuntda {events} alamat · Soňky ölçegde {active}/{links} baglanyşyk'],
  nodeVideoHelp:[
    'Yüksek indirme hızı en az iki saniye düşerken telefondan veri gelmeye devam etti. Yalnızca trafik sayaçları ölçülür. Uygulama veya video oynatma durumu bilinmez.',
    'Signals count a sharp download drop for at least two seconds while uploads continue. Only traffic counters are used. App and playback state are unknown.',
    'Учитывается резкое падение загрузки минимум на две секунды при продолжающейся отдаче. Измеряются только счётчики трафика. Приложение и состояние проигрывателя неизвестны.',
    'Ýüklemek dowam edýärkä göçürip alyş tizliginiň azyndan iki sekunt peselmegi hasaplanýar. Diňe trafik sanlary ölçelýär. Programma ýa-da wideonyň ýagdaýy belli däl.'],
  engineVideoRestore:['Önceki mobil sürüme dön','Return to prior mobile build','Вернуть предыдущую мобильную сборку','Öňki mobil wersiýa dolan'],
  engineVideoConfirm:[
    'Yalnız bu node’a ocserv {build} kurulsun mu? iPhone bağlantılarında büyük paketler kaybolursa mevcut TCP yolu kullanılır. Genel MTU ayarı ve diğer sunucular korunur. Aktif oturum varken geçiş yapılmaz. Yeni girişler kısa süre bekleyebilir.',
    'Install ocserv {build} on this node only? iPhone sessions can use the existing TCP path when large packets are lost. The global MTU and other servers stay unchanged. Active sessions prevent the switch. New logins may pause briefly.',
    'Установить ocserv {build} только на этот узел? При потере крупных пакетов на iPhone используется действующий канал TCP. Общий MTU и другие серверы сохраняются. Активные сеансы блокируют переход. Новые подключения могут ненадолго задержаться.',
    'Diňe şu noda ocserv {build} gurnalsynmy? iPhone uly paketleri ýitirse, häzirki TCP ýoly ulanylar. Umumy MTU we beýleki serwerler üýtgemez. Işjeň sessiýalar bar bolsa geçilmez. Täze girişler biraz garaşyp biler.'],
  engineVideoRestoreConfirm:[
    'Bu node’da önceki ocserv {build} dosyaları doğrulanarak geri yüklensin mi? Müşteri ve ağ ayarları korunur. Aktif oturum varken geçiş yapılmaz. Yeni girişler kısa süre bekleyebilir.',
    'Verify and restore the previous ocserv {build} files on this node? Customer and network settings are preserved. The switch requires an idle node. New logins may pause briefly.',
    'Проверить и вернуть прежние файлы ocserv {build} на этом узле? Клиенты и настройки сети сохранятся. Переход возможен только без активных сеансов. Новые подключения могут ненадолго задержаться.',
    'Şu nodda öňki ocserv {build} faýllary barlanyp dikeldilsinmi? Müşderi we tor sazlamalary saklanar. Diňe boş nodda geçiler. Täze girişler biraz garaşyp biler.'],
  engineProceed:['Eşitle','Continue','Продолжить','Deňle'],
  engineWait:['Boşalınca eşitle','Match when idle','Обновить после выхода всех','Boşanda deňle'],
  engineWaitConfirm:[
    'Node boşaldığında ocserv {build} kurulsun mu? Panel en fazla 24 saat bekler ve yalnızca bir kez dener. Açık oturumlar zorla kapatılmaz. Geçiş sırasında yeni girişler kısa süre durur.',
    'Install ocserv {build} when the node is idle? The panel waits up to 24 hours and makes one attempt. Active sessions are never forced to close. New sign-ins pause briefly during the switch.',
    'Установить ocserv {build}, когда узел освободится? Панель будет ждать до 24 часов и сделает одну попытку. Активные сеансы не будут прерваны. При обновлении новые входы ненадолго приостановятся.',
    'Node boşanda ocserv {build} gurnalsynmy? Panel iň köp 24 sagat garaşar we diňe bir gezek synanyşar. Açyk sessiýalar mejbury ýapylmaz. Geçiş wagtynda täze girişler gysga wagtlyk saklanar.'],
  engineWaiting:['Node’un boşalması bekleniyor.','Waiting for the node to become idle.','Ожидание завершения активных сеансов.','Nodyň boşamagyna garaşylýar.'],
  engineCancelWait:['Beklemeyi iptal et','Cancel scheduled change','Отменить ожидание','Garaşmagy ýatyr'],
  engineCancelConfirm:[
    'Bu node için bekleyen motor eşitlemesi iptal edilsin mi? Açık oturumlar korunur.',
    'Cancel the pending engine change for this node? Active sessions stay open.',
    'Отменить ожидающее обновление на этом узле? Активные сеансы сохранятся.',
    'Şu nodda garaşylýan deňleme ýatyrylsynmy? Açyk sessiýalar saklanar.'],
  engineCancelled:['Bekleyen eşitleme iptal edildi.','Scheduled change cancelled.','Ожидающее обновление отменено.','Garaşylýan deňleme ýatyryldy.'],
  engineConfirm:[
    'Ana sunucudaki ocserv {build} derlemesi bu node’a kurulsun mu? Açık oturumlar kapatılmaz. Node meşgulse oturumlar bittikten sonra tekrar dene. Geçiş sırasında yeni girişler kısa süre durur. Sistem uyumsuzsa veya bir bileşen eksikse hazırlık başarısız olabilir.',
    'Install the main server’s ocserv {build} build on this node? Active sessions stay open. If the node is busy, retry after sessions end. New sign-ins pause briefly during the switch. Preparation may fail on an incompatible system or if components are missing.',
    'Установить на этом узле сборку ocserv {build} с основного сервера? Активные сеансы сохранятся. Если узел занят, повторите после завершения сеансов. При переходе новые входы ненадолго приостановятся. Для подготовки нужны совместимая система и все компоненты.',
    'Esasy serwerdäki ocserv {build} wersiýasyny şu noda gurnamalymy? Açyk sessiýalar ýapylmaz. Node işli bolsa, sessiýalar gutarandan soň gaýtadan synanyş. Geçiş wagtynda täze girişler gysga wagtlyk saklanar. Ulgam gabat gelmese ýa-da zerur bölekler ýetmese, taýýarlyk şowsuz bolup biler.'],
  engineQueued:['VPN motoru eşitleme isteği sırada.','VPN engine change queued.','Смена VPN-сервера в очереди.','VPN hereketlendirijisini deňlemek nobatda.'],
  engineRunning:['VPN motoru eşitleniyor.','Updating the VPN engine.','Идёт синхронизация VPN-сервера.','VPN hereketlendirijisi deňlenýär.'],
  engineInstalled:['VPN motoru kuruldu.','VPN engine installed.','ПО VPN-сервера установлено.','VPN hereketlendirijisi gurnaldy.'],
  engineUnchanged:['İstenen derleme zaten kurulu.','Requested build already installed.','Нужная сборка уже установлена.','Gerekli wersiýa eýýäm gurnalan.'],
  engineBusy:['Node meşgul. VPN motoru değişmedi.','Node busy. The VPN engine was not changed.','Узел занят. Версия VPN-сервера не изменилась.','Node işli. VPN hereketlendirijisi üýtgemedi.'],
  engineUnsupported:['Desteklenmeyen sistem','Unsupported system','Система не поддерживается','Goldanylmaýan ulgam'],
  platformTitle:['Sistem uyumluluğu','System compatibility','Совместимость систем','Ulgam utgaşyklygy'],
  platformPanel:['Ana panel','Main panel','Основная панель','Esasy panel'],
  platformNode:['Node ajanı','Node agent','Агент узла','Node agenti'],
  platformTunnel:['Tünel ajanı','Tunnel agent','Агент туннеля','Tunel agenti'],
  platformEngine:['Özel VPN motoru','Custom VPN engine','Специальная сборка VPN','Ýörite VPN hereketlendirijisi'],
  platformTarget:['Kurulum hedefi','Install target','Целевая система','Gurnama maksady'],
  platformTrial:['Test aşamasında','In testing','Тестируется','Synagda'],
  platformLabOnly:['Yalnızca laboratuvarda','Lab only','Только в лаборатории','Diňe barlaghanada'],
  platformHint:[
    'Yalnızca amd64 hedefleri listelenir. Kurulum hedefi, paketin yayımlandığını veya kurulumun tamamlandığını göstermez.',
    'Only amd64 targets are listed. An install target does not confirm package publication or successful installation.',
    'Показаны только системы amd64. Наличие целевой системы не подтверждает публикацию пакета или успешную установку.',
    'Diňe amd64 ulgamlary görkezilýär. Maksatlaýyn ulgamyň sanawda bolmagy paketiň çykarylandygyny ýa-da gurnamanyň üstünlikli tamamlanandygyny aňlatmaýar.'],
  enginePlatformError:['Bu sistem için uygun VPN paketi yok.','No VPN package is available for this platform.','Для этой системы нет пакета VPN.','Bu ulgam üçin laýyk VPN paketi ýok.'],
  engineReleaseError:['Yayımlanan sürüm doğrulanamadı.','Could not verify the published release.','Не удалось подтвердить опубликованную версию.','Çykarylan wersiýa tassyklanmady.'],
  engineDownloadError:['VPN paketi indirilemedi veya dosya bütünlüğü doğrulanamadı.','Could not download the VPN package or verify its integrity.','Не удалось скачать пакет VPN или проверить его целостность.','VPN paketini göçürip almak ýa-da bitewüligini barlamak başartmady.'],
  engineStageError:['VPN paketi kuruluma hazırlanamadı.','Could not prepare the VPN package for installation.','Не удалось подготовить пакет VPN к установке.','VPN paketini gurnamaga taýýarlamak başartmady.'],
  engineVerifyError:['VPN motoru kurulum öncesi kontrolden geçemedi.','The VPN engine failed the pre-installation check.','Проверка VPN-сервера перед установкой не пройдена.','VPN hereketlendirijisi gurnamadan öňki barlagdan geçmedi.'],
  engineLaunchError:['Node eşitleme işlemini başlatamadı.','The node could not start the engine change.','Узел не смог запустить обновление VPN-сервера.','Node deňleme amalyny başlap bilmedi.'],
  engineFailed:['VPN motoru eşitlenemedi. Node’u ve gerekli bileşenleri kontrol et.','VPN engine change failed. Check the node and its dependencies.','Сбой синхронизации. Проверьте узел и необходимые компоненты.','VPN hereketlendirijisi deňlenmedi. Nody we zerur bölekleri barla.'],
  engineRollback:['Önceki VPN motoruna dönüldü.','Previous VPN engine restored.','Восстановлена предыдущая версия VPN-сервера.','Öňki VPN hereketlendirijisi dikeldildi.'],
  engineExpired:['Eşitleme isteğinin süresi doldu. Node’u kontrol et.','Request expired. Check the node.','Срок запроса истёк. Проверьте узел.','Deňleme talabynyň wagty gutardy. Nody barla.'],
  engineUnconfirmed:['Son motor durumu doğrulanamadı.','Current engine status unavailable.','Не удалось подтвердить состояние VPN-сервера.','VPN hereketlendirijisiniň häzirki ýagdaýy tassyklanmady.'],
  nodeTitle:['VPN node durumu','VPN node health','Состояние узла VPN','VPN nody ýagdaýy'],
  nodeAccountSync:['Node müşteri eşitlemesi','Node account sync','Синхронизация клиентов узла','Nodda müşderileri deňleşdirmek'],
  nodeSyncDelayed:['Güncel müşteri listesi henüz doğrulanmadı.','The node has not confirmed the latest customer list.','Узел ещё не подтвердил актуальный список клиентов.','Nod müşderileriň täze sanawyny entek tassyklamady.'],
  nodeSaved:['Node kaydedildi.','Node saved.','Узел сохранён.','Node ýatda saklandy.'],
  nodeAccessSaved:['Müşteri node izinleri güncellendi.','Node grants updated.','Доступ клиентов к узлам обновлён.','Müşderi node rugsatlary täzelendi.'],
  nodeTransferHint:['Kopmayı önlemek için önce hedefi ekle. Eşitlemeyi ve yeni bağlantıyı doğruladıktan sonra eski node’dan ayır.',
    'To avoid interruption, add the destination first. Verify synchronization and the new connection before removing the source.',
    'Для плавного перехода сначала добавьте новый узел. Проверьте синхронизацию и подключение перед удалением старого доступа.',
    'Birikme üzülmez ýaly ilki maksat nody goş. Sinhronlaşmagy we täze birikmäni barlap, soň köne noddan aýyr.'],
  nodeGeneralEnds:['Genel erişim sona erecek.','General access will end.','Общий доступ прекратится.','Umumy rugsat tamamlanar.'],
  nodeAllEnds:['Gelecekte eklenecek node’lara otomatik erişim sona erecek.','Automatic access to future nodes will end.','Автодоступ к новым узлам прекратится.','Geljekki nodlara awtomatik rugsat tamamlanar.'],
  nodeUnconfirmed:['Oturum sayısı doğrulanamadı','Session count could not be verified','Число сеансов не подтверждено','Sessiýa sany tassyklanmady'],
  nodeRemotePending:['Uzak oturumlar için node eşitlemesi bekleniyor.','Remote sessions are pending node sync.','Удалённые сеансы ожидают синхронизации.','Uzak sessiýalar node sinhronlaşmagyna garaşýar.'],
  nodeSetupEvent:['Node kurulum işlemi','Node setup','Настройка узла','Node gurnamasy'],
  nodeSettingsEvent:['Node ayarları güncellendi','Node settings updated','Настройки узла обновлены','Node sazlamalary täzelendi'],
  nodeFailoverEvent:['Otomatik yedeğe geçiş ayarı güncellendi','Failover setting updated','Настройка автоперехода обновлена','Awtomatiki geçiş sazlamasy täzelendi'],
  nodeHeading:['VPN node’ları','VPN nodes','Узлы VPN','VPN nodlary'],
  nodeOptions:['Node ayarları','Node settings','Настройки узла','Node sazlamalary'],
  nodeEditIp:['IP değiştir','Change IP','Сменить IP','IP çalyş'],
  nodeEditDomain:['Alan adı değiştir','Change domain','Сменить домен','Domen çalyş'],
  nodeRemoveFromPanel:['Node’u panelden sil','Remove node from panel','Удалить узел из панели','Nody panelden aýyr'],
  nodeIpNeeded:['Kayıtlı IPv4 yok. Doğrulama için mevcut VPS’in IPv4 adresini gir.',
    'No IPv4 address is on file. Enter the current VPS IPv4 address for verification.',
    'IPv4 не указан. Для проверки введите IPv4 текущего VPS.',
    'IPv4 ýazga alynmady. Barlamak üçin häzirki VPS-iň IPv4 salgysyny giriziň.'],
  nodeIpHint:['Yalnızca aynı VPS’in IP’si değiştiyse kullan. DNS’i yeni IPv4 adresine yönlendir. Farklı bir sunucu için “Yeni VPS’e geç” seçeneğini kullan.',
    'Use this only if the same VPS changed IP. Point DNS to its new IPv4 address. For a different server, choose “Switch to new VPS”.',
    'Используйте только при смене IP на том же VPS. Направьте DNS на новый IPv4. Для другого сервера выберите «Перейти на новый VPS».',
    'Diňe şol VPS-iň IP-si üýtgän bolsa ulan. DNS-i täze IPv4 salgysyna gönükdir. Başga serwer üçin “Täze VPS-e geç” saýla.'],
  nodeDomainEditHint:['Yeni alan adını yalnızca bu VPS’in IPv4 adresine yönlendir. Geçiş tamamlanana kadar eski alan adını da koru.',
    'Point the new domain only to this VPS’s IPv4 address. Keep the old domain working until the switch is complete.',
    'Направьте новый домен только на IPv4 этого VPS. Сохраните старый домен до завершения перехода.',
    'Täze domeni diňe şu VPS-iň IPv4 salgysyna gönükdiriň. Geçiş tamamlanýança öňki domeni saklaň.'],
  nodeRemoveCounts:['Atanan müşteri {count} · Açık oturum {sessions} · Tünel çıkışı {exits}',
    'Assigned customers {count} · Open sessions {sessions} · Tunnel exits {exits}',
    'Назначено клиентов {count} · Открыто сеансов {sessions} · Выходы туннелей {exits}',
    'Bellenen müşderi {count} · Açyk sessiýa {sessions} · Tunel çykyşy {exits}'],
  nodeClearExit:['Silmek için önce tünel çıkışını değiştir.','Change the tunnel exit before removing this node.',
    'Перед удалением смените выход туннеля.','Aýyrmazdan öň tunel çykyşyny çalşyň.'],
  nodeWaitSessions:['Silmek için açık oturumların kapanmasını bekle.','Wait for open sessions to end before removal.',
    'Перед удалением дождитесь закрытия сеансов.','Aýyrmazdan öň açyk sessiýalaryň gutarmagyna garaşyň.'],
  nodeSaveFirst:['Önce değişiklikleri kaydet veya geri al.','Save or undo your edits first.',
    'Сначала сохраните или отмените изменения.','Ilki üýtgeşmeleri ýatda saklaň ýa-da yzyna alyň.'],
  nodePastSync:['Önceki motor eşitleme isteğinin süresi doldu.','A previous engine sync request expired.',
    'Срок предыдущего запроса синхронизации движка истёк.','Öňki hereketlendirijini deňleşdirmek talabynyň wagty gutardy.'],
  nodeMaintenance:['Bakım modu','Maintenance mode','Режим обслуживания','Tehniki hyzmat tertibi'],
  nodeMaintenanceHint:['Yeni bağlantıları durdurur. Açık oturumlar korunur.','Blocks new connections. Existing sessions stay open.','Блокирует новые подключения. Текущие сеансы сохраняются.','Täze birikmeler saklanar. Açyk sessiýalar dowam eder.'],
  nodePrivate:['Yalnız atanan müşteriler','Assigned customers only','Только назначенные клиенты','Diňe bellenen müşderiler'],
  nodeShared:['Genel erişime açık','Open to general access','Доступен для общего доступа','Umumy rugsat açyk'],
  nodeAutomatic:['Otomatik yedeğe geçiş','Automatic failover','Автопереход на резервный узел','Ätiýaçlyk serwere awtomatik geçiş'],
  profileBalance:['Kişisel profillerde yük dağıtımı','Load balancing for personal profiles','Балансировка нагрузки для личных профилей','Şahsy profillerde ýük paýlanyşy'],
  profileBalanceHelp:[
    'Kişisel kurulum linki açıldığında, izinli ve sağlıklı tüneller ile node’lar arasından daha az oturumlu olanı öne çıkarır. Açık bağlantılara dokunmaz.',
    'Opening a personal setup link puts a healthy, authorized tunnel or node with fewer sessions first. Active connections stay in place.',
    'При открытии личной ссылки первым будет доступный клиенту исправный туннель или узел с меньшим числом сеансов. Текущие соединения сохранятся.',
    'Şahsy gurnama salgysy açylanda rugsat berlen, işleýän tunelleriň we nodlaryň arasynda sessiýasy az bolan öňe geçýär. Işjeň birikmeler üýtgemeýär.'
  ],
  profileBalanceOn:[
    'Sıra, en az iki girişin güncel ölçümü varsa değişir. Elle yapılan seçim, ortak bağlantı ve yüklü profiller korunur.',
    'Order changes only when at least two entries have recent measurements. Manual selections, shared links and installed profiles stay unchanged.',
    'Порядок меняется при свежих данных минимум по двум точкам входа. Ручной выбор, общие ссылки и установленные профили не меняются.',
    'Diňe häzirki maglumatly azyndan iki giriş bar bolsa tertip üýtgär. Elde saýlanan serwer, umumy salgylanma we öň gurlan profiller üýtgemez.'
  ],
  profileBalanceOff:['Kişisel profillerde yük dağıtımı kapatılsın mı?','Turn off load balancing for personal profiles?','Отключить балансировку для личных профилей?','Şahsy profillerde ýük paýlanyşyny ýapmalymy?'],
  profileBackup97:['Ortak profildeki ikinci adres','Second address in the shared profile',
    'Второй адрес в общем профиле','Umumy profildäki ikinji salgy'],
  profileNoBackup97:['Yedek adres yok','No backup address','Нет резервного адреса','Ätiýaçlyk salgy ýok'],
  endpointChecks97:['Bu adres için DNS, TCP ve TLS ölçülür. Yerel denetimler için ilgili sunucuyu seç.',
    'This address is checked for DNS, TCP and TLS. Select the corresponding server for local checks.',
    'Для этого адреса проверяются DNS, TCP и TLS. Для локальных проверок выберите сам сервер.',
    'Bu salgy üçin DNS, TCP we TLS barlanýar. Ýerli barlaglar üçin degişli serweri saýla.'],
  nodeAutoReady97:['İki Node hazır. Otomatik geçiş kapalı.','Both nodes are ready. Automatic failover is off.',
    'Оба узла готовы. Автопереход выключен.','Iki nod hem taýýar. Awtomatiki geçiş öçürilen.'],
  nodeAutoHint:['{from} çevrimdışı kalırsa genel erişim adresi {to} olarak değişebilir. Özel atamalar korunur. Kayıtlı profilin yeniden içe aktarılması gerekebilir.',
    'If {from} stays offline, general access may switch to {to}. Explicit assignments stay unchanged. Saved profiles may need to be imported again.',
    'Если {from} остаётся недоступным, общий адрес может смениться на {to}. Личные назначения сохранятся. Может потребоваться повторный импорт профиля.',
    '{from} elýeterli bolmasa, umumy giriş {to} serwerine geçip biler. Ýörite bellenenler üýtgemez. Profili täzeden ýüklemek gerek bolup biler.'],
  nodeAutoOnce:['Geçişten sonra otomatik yedek kapanır. Eski sunucuya otomatik dönüş yapılmaz.','Automatic failover turns off after one switch. There is no automatic switch back.','После одного переключения автопереход отключится. Автоматического возврата нет.','Bir geçişden soň awtomatiki geçiş öçýär. Öňki serwere awtomatiki gaýdylmaýar.'],
  nodeAutoLast:['Son otomatik geçiş','Last automatic failover','Последний автопереход','Soňky awtomatiki geçiş'],
  nodeAutoOff:['Otomatik yedeğe geçiş kapatılsın mı?','Turn automatic failover off?','Отключить автопереход?','Awtomatiki geçiş öçürilsinmi?'],
  nodeBatch:['Ajanları güncelle','Update agents','Обновить агенты','Agentleri täzele'],
  nodeBatchConfirm:['{count} node’un yönetim ajanı v{version} güncellemesi için sıraya alınsın mı? VPN motorları korunur.',
    'Queue the v{version} agent update for {count} nodes? VPN engines stay unchanged.',
    'Поставить обновление агентов до v{version} в очередь для узлов ({count})? Версии VPN-серверов сохранятся.',
    '{count} nodyň dolandyryş agentini v{version} wersiýasyna täzelemek üçin nobata goşmalymy? VPN hereketlendirijileri üýtgemez.'],
  newTunnelType88:['Tünel','Tunnel','Туннель','Tunel'],
  newNodeType88:['Node','Node','Узел','Nod'],
  newServer88:['Müşteri sunucusu','Customer server','Сервер клиента','Müşderiniň serweri'],
  newSeveral88:['Birden fazla sunucu','Multiple servers','Несколько серверов','Birnäçe serwer'],
  newNodesAll88:['Ana sunucu hariç mevcut ve yeni node’ları kapsar.','Includes current and future nodes except the main server.','Все текущие и будущие узлы, кроме основного сервера.','Esasy serwerden başga häzirki we täze nodlary öz içine alýar.'],
  newNodesError88:['Node listesi alınamadı. Formu yeniden aç.','Could not load nodes. Reopen the form.','Не удалось загрузить узлы. Откройте форму заново.','Nodlaryň sanawy alynmady. Formany täzeden aç.'],
  nodeSelectAll:['Tümünü seç','Select all','Выбрать все','Ählisini saýla'],
  nodeMore:['Durum ve araçlar','Status and tools','Состояние и инструменты','Ýagdaý we gurallar'],
  singleServer97: ['Tek sabit sunucu','One fixed server','Один назначенный сервер','Bir bellenen serwer'],
  backupPair97: ['Ana ve yedek','Primary + backup','Основной и резерв','Esasy we ätiýaçlyk'],
  backupAdd97: ['Yedek ekle','Add backup','Добавить резерв','Ätiýaçlyk goş'],
  backupAsk97: ['Yedek sunucu eklensin mi?','Add this backup server?','Добавить резервный сервер?','Ätiýaçlyk serwer goşmalymy?'],
  backupSaved97: ['Yedek eklendi. Kişisel profili yenile.','Backup added. Refresh the personal profile.','Резерв добавлен. Обновите личный профиль.','Ätiýaçlyk goşuldy. Şahsy profili täzeläň.'],
  backupPick97: ['Ana sunucu sabit. Hazır bir yedek seç.','The primary is locked. Choose one ready backup.','Основной сервер закреплён. Выберите один готовый резерв.','Esasy serwer üýtgemeýär. Taýýar ätiýaçlyk serweri saýlaň.'],
  backupNone97: ['Hazır yedek yok. Node eşitlemesini veya tünel durumunu kontrol et.','No backup is ready. Check node sync or tunnel status.','Нет готового резерва. Проверьте синхронизацию узла или туннель.','Taýýar ätiýaçlyk ýok. Nod sinhronlaşygyny ýa-da tuneli barlaň.'],
  backupReview97: [
    'Ana sunucu · {primary}\nYedek · {backup}',
    'Primary · {primary}\nBackup · {backup}',
    'Основной · {primary}\nРезерв · {backup}',
    'Esasy · {primary}\nÄtiýaçlyk · {backup}'],
  backupEffect97: [
    'Müşteri iki sunucuya da erişebilir. Açık oturumlar taşınmaz. Kesinti doğrulanırsa kişisel profil yenilendiğinde hazır yedek öne çıkar. Yük dengeleme bu seçimi değiştirmez.',
    'The customer can use both servers. Live sessions stay in place. On a confirmed outage, refreshing the personal profile puts a ready backup first. Load balancing respects this priority.',
    'Клиент получит доступ к обоим серверам. Текущие сеансы не переносятся. При подтверждённом сбое после обновления личного профиля готовый резерв будет первым. Балансировка сохраняет этот приоритет.',
    'Müşderi iki serweri hem ulanyp biler. Açyk sessiýalar geçirilmeýär. Bökdençlik tassyklansa, şahsy profil täzelenende taýýar ätiýaçlyk birinji görkezilýär. Ýük paýlanyşy bu ileri tutulmany üýtgetmeýär.'],
  accessTitle90: ['Sunucu erişimi','Server access','Доступ к серверам','Serwerlere giriş'],
  accessSearch90: ['Ad veya domain ara','Name or domain','Имя или домен','At ýa-da domen gözle'],
  accessSort90: ['Sunucuları sırala','Sort servers','Порядок серверов','Serwerleri tertiple'],
  accessByName90: ['Ad A–Z','Name A–Z','По имени','At A–Z'],
  accessCount90: ['{count} seçili','{count} selected','Выбрано {count}','{count} saýlandy'],
  accessNodes90: ['Tüm node’lar','All nodes','Все узлы','Ähli nodlar'],
  accessNone90: ['Sunucu bulunamadı.','No servers found.','Серверы не найдены.','Serwer tapylmady.'],
  accessLocal90: ['Mevcut ana sunucu izni korunur.','Existing main server access is kept.','Текущий доступ к основному серверу сохранится.','Esasy serwere bar bolan rugsat saklanar.'],
  accessSaved90: ['Sunucu erişimi kaydedildi.','Server access saved.','Доступ к серверам сохранён.','Serwerlere giriş ýatda saklandy.'],
  accessAddTitle91: ['Erişim eklensin mi?','Add server access?','Добавить доступ?','Giriş rugsady goşulsynmy?'],
  accessAdd91: ['Erişim ekle','Add access','Добавить доступ','Rugsat goş'],
  accessKeep91: ['Mevcut izinler ve açık VPN bağlantıları korunur.','Existing access and active VPN connections are preserved.',
    'Текущие права доступа и активные VPN-подключения сохранятся.','Öňki rugsatlar we işjeň VPN birikmeleri saklanar.'],
  accessNow91: ['İzinler hemen kaydedilecek','Permissions will be saved immediately','Права будут сохранены сразу','Rugsatlar derrew ýatda saklanar'],
  accessAdded91: ['Erişim eklendi.','Access added.','Доступ добавлен.','Giriş rugsady goşuldy.'],
  nodeAccess:['Node erişimi','Node access','Доступ к узлам','Node rugsady'],
  nodeBulk:['Toplu işlem','Bulk actions','Группа клиентов','Toparlaýyn amal'],
  nodeAssigned:['Atanan müşteriler','Assigned customers','Назначенные клиенты','Bellenen müşderiler'],
  nodeAddMember:['Müşteri ekle','Add customers','Добавить клиентов','Müşderi goş'],
  nodeMoveMember:['Başka sunucuya taşı','Move to another server','Перенести на другой сервер','Başga serwere geçir'],
  nodeRemoveMember:['Yalnız bu node’dan ayır','Remove from this node only','Убрать только с этого узла','Diňe şu noddan aýyr'],
  nodeAll:['Tüm node’lar (gelecekler dahil)','All nodes, including future ones','Все узлы, включая будущие','Ähli nodlar (geljekdäkiler hem)'],
  nodeAllHint:['Ana sunucu hariç mevcut ve yeni node’ları kapsar. Tünel izinleri korunur.','Includes present and future nodes except the main server. Tunnel grants are kept.','Все текущие и будущие узлы, кроме основного сервера. Права на туннели сохранятся.','Esasy serwerden başga häzirki we täze nodlary öz içine alýar. Tunel rugsatlary saklanar.'],
  nodeDefaultAccess:['Varsayılan (node seçilmedi)','No custom node assignment','Без отдельного назначения','Aýratyn node belleme'],
  nodeSelected:['Sunucu seç','Choose servers','Выбрать серверы','Serwer saýla'],
  nodeReplaceSelection:['Node izinlerini değiştir','Replace node grants','Заменить доступ к узлам','Node rugsatlaryny çalyş'],
  nodeReset:['Node atamalarını temizle','Clear node grants','Сбросить назначения узлов','Node bellemelerini aýyr'],
  nodeResetHint:['Tüneller korunur. Tüneli kalmayan hesaplar genel VPN erişimine döner.','Tunnels are kept. Accounts without a tunnel regain general VPN access.','Туннели сохраняются. Без туннелей аккаунт вернётся к общему доступу VPN.','Tuneller saklanar. Tunelsiz hasaplar umumy VPN rugsadyna gaýdyp geler.'],
  nodeSelectHint:['Genel VPN erişimi seçtiğin sunucularla sınırlanır. Mevcut tünel izinleri korunur.','General VPN access becomes limited to your choices. Tunnel grants are kept.','Общий доступ к VPN ограничится выбранными серверами. Туннели сохранятся.','Umumy VPN rugsady saýlan serwerleriň bilen çäklener. Tunel rugsatlary saklanar.'],
  nodeRemoveHint:['Hesap silinmez. Diğer izinler korunur. Tüm node’lar izni sabit listeye dönüşür.','Accounts and other grants are kept. All-node access becomes a fixed list.','Аккаунты и другие разрешения сохранятся. Доступ ко всем узлам станет фиксированным списком.','Hasap we beýleki rugsatlar saklanar. Ähli nodlara rugsat hemişelik sanawa geçer.'],
  nodeReconnect:['Parola ve kişisel bağlantı korunur. Adres değiştiyse profilin yeniden içe aktarılması gerekebilir.','Passwords and personal links are kept. Address changes may require importing the profile again.','Пароль и личная ссылка сохраняются. При смене адреса может потребоваться повторный импорт профиля.','Açar söz we şahsy baglanyşyk saklanar. Salgy üýtgese, profili täzeden ýüklemek gerek bolup biler.'],
  nodeNoTunnel:['Tünel ekleme','No tunnel','Без туннеля','Tunel goşma'],
  nodeNoGrant:['Özel node yok','No assigned node','Нет назначенных узлов','Bellenen node ýok'],
  nodeKeepTunnel:['Tünel izinleri korunur.','Tunnel grants are kept.','Доступ к туннелям сохранится.','Tunel rugsatlary saklanar.'],
  nodeChoose:['Sunucu seç','Select a server','Выберите сервер','Serwer saýla'],
  nodeConfirmShare:['Genel erişimli tüm hesaplar bu node’a bağlanabilecek.','Every general-access account will be able to connect to this node.','К этому узлу смогут подключаться все аккаунты с общим доступом.','Umumy rugsatly ähli hasaplar bu noda birigip biler.'],
  nodeConfirmPrivate:['Bu node yalnız atanan müşterilere açık olacak. Genel erişimli hesapların bağlantıları kapanabilir.','Only assigned customers will have access. General-access sessions may close.','Узел останется только у назначенных клиентов. Сеансы общего доступа могут завершиться.','Diňe bellenen müşderiler birigip biler. Umumy rugsatly sessiýalar ýapylyp biler.'],
  nodeStart:['Kurulumu başlat','Start setup','Начать установку','Gurnamaga başla'],
  nodeContinue:['Kuruluma devam et','Continue setup','Продолжить установку','Gurnamany dowam et'],
  nodeAddress:['IP veya domain değiştir','Change IP or domain','Сменить IP или домен','IP ýa domen çalyş'],
  nodeSameVps:['Aynı VPS · IP veya alan adı','Same VPS · IP or domain','Тот же VPS · IP или домен','Şol VPS · IP ýa domen'],
  nodeReplace:['Yeni VPS’e geç','Switch to new VPS','Перейти на новый VPS','Täze VPS-e geç'],
  nodeNewVpsHint:['Yeni VPS’in IPv4 adresini gir. Bu Node ve müşteri atamaları korunur. Kurulum için tek kullanımlık yeni bir kod alacaksın.',
    'Enter the new VPS IPv4 address. This node and customer assignments stay in place. You will get a new one-time setup code.',
    'Введите IPv4 нового VPS. Узел и назначения клиентов сохранятся. Вы получите новый одноразовый код установки.',
    'Täze VPS-iň IPv4 salgysyny giriz. Node we müşderileriň serwer sazlamalary saklanar. Gurnamak üçin täze bir gezeklik kod alarsyň.'],
  nodeSameVpsPending:['IP değişikliği için eski VPS yanıt vermeli. Farklı bir sunucuya geçiyorsan aynı Node için yeni kod al.',
    'Changing just the IP requires a reply from the original VPS. For a different server, get a new code for this same node.',
    'Для смены IP нужен ответ прежнего VPS. Если меняется и сервер, получите код для нового VPS на этом же узле.',
    'IP çalşygy üçin öňki VPS-den jogap gerek. Serwer hem üýtgän bolsa, şu Node arkaly täze kod al.'],
  nodeReplacementGuide:['Yeni kurulumda komutu yeni VPS’te root olarak çalıştır. Node zaten kuruluysa yeniden kayıt seçeneğini aç. Kodu yalnızca sorulduğunda gir.',
    'For a fresh install, run the command as root on the new VPS. If the node is already installed, open the re-enrollment option. Enter the code only when prompted.',
    'Для новой установки выполните команду от root на новом VPS. Если узел уже установлен, откройте повторную регистрацию. Вводите код только по запросу.',
    'Täze gurnama üçin buýrugy täze VPS-de root hökmünde işlet. Node eýýäm gurnalan bolsa, gaýtadan hasaba alyş bölümine gir. Kody diňe soralanda giriz.'],
  nodeCopyInstaller:['Kurulum komutunu kopyala','Copy installation command','Копировать команду установки','Gurnama buýrugyny göçür'],
  nodeToVpsConsent:['Bu IP isteği yerine aynı Node için yeni bir VPS kaydı hazırlanacak. Müşteri atamaları korunur. Yeni adres doğrulandıktan sonra geçişi ayrıca onayla.',
    'Replace this IP request with a new VPS registration for the same node. Customer assignments stay in place. Confirm the switch separately after verification.',
    'Вместо смены IP будет создана заявка на новый VPS для того же узла. Назначения клиентов сохранятся. После проверки подтвердите переход отдельно.',
    'IP çalşygynyň ýerine şu Node üçin täze VPS hasaba alnar. Müşderileriň sazlamalary saklanar. Barlagdan soň geçişi aýratyn tassykla.'],
  nodeRetryTitle:['Yeni VPS’te Node zaten kurulu mu?','Node already installed on the new VPS?','Узел уже установлен на новом VPS?','Täze VPS-de Node eýýäm gurnaldymy?'],
  nodeRetryHelp:['İptal veya süre aşımı sonrası 401 aldıysan bu komutu yalnız aynı yeni VPS’te çalıştır. İstendiğinde bu Node’un yeni kodunu gir. Eski VPS’te çalıştırma.',
    'If a cancelled or expired setup returned 401, run this only on the same replacement VPS. Enter this node’s new code when prompted. Never run it on the old VPS.',
    'При ошибке 401 после отмены или истечения срока запустите команду только на том же новом VPS. По запросу введите новый код этого узла. Не запускайте на старом VPS.',
    'Ýatyrylandan ýa möhleti geçenden soň 401 alsaň, bu buýrugy diňe şol täze VPS-de işlet. Soralanda şu Node üçin täze kody giriz. Köne VPS-de işletme.'],
  nodeCopyRetry:['Yeniden kayıt komutunu kopyala','Copy re-enrollment command','Скопировать команду перерегистрации','Gaýtadan hasaba alyş buýrugyny göçür'],
  nodeSwitchBlocked:['Eski VPS’te açık görünen oturumlar var. İsteği iptal etme, atamaları değiştirme. Oturumlar bitince tekrar dene. Eski VPS kapalıysa “Şimdi geçir” göründüğünde kullan.',
    'The old VPS still shows sessions. Keep this request and the customer assignments. Retry when sessions end. If the old VPS is powered off, use “Switch now” when available.',
    'На старом VPS ещё числятся сеансы. Не отменяйте заявку и не меняйте назначения. Повторите после завершения сеансов. Если старый VPS выключен, дождитесь кнопки «Переключить сейчас».',
    'Öňki VPS-de açyk sessiýalar görünýär. Talaby ýatyrma, müşderileriň sazlamalaryny üýtgetme. Sessiýalar gutaranda gaýtadan synanyş. Öňki VPS öçürilen bolsa, “Häzir geçir” görünende ulan.'],
  nodeCancelVps:['Yeni VPS’in kurulum kodu ve bekleyen kaydı geçersiz olacak. Tekrar bağlamak için aynı Node’dan yeni kod gerekir. Müşteri atamaları korunur. DNS’i kontrol et.',
    'This revokes the setup code and pending registration on the new VPS. Reconnecting requires a new code for this same node. Customer assignments stay in place. Check DNS.',
    'Код установки и ожидающая регистрация нового VPS станут недействительными. Для повторного подключения нужен новый код этого узла. Назначения клиентов сохранятся. Проверьте DNS.',
    'Täze VPS-iň gurnama kody we garaşylýan hasaba alnyşy ýatyrylar. Gaýtadan birikmek üçin şol Node-dan täze kod almaly. Müşderileriň sazlamalary saklanar. DNS-i barla.'],
  nodeNewIp:['Hedef VPS’in genel IPv4 adresi','Public IPv4 of the target VPS','Публичный IPv4 целевого VPS','Maksat VPS-iň açyk IPv4 salgysy'],
  nodeAddressHint:['Aynı VPS için yeni alan adını da bu IPv4 adresine yönlendir. Geçiş bitene kadar eski DNS kaydını koru. Yeni VPS için önce kurulumu tamamla. Doğrulamada tek bir A kaydı gerekir. AAAA kaydını kaldır.',
    'On the same VPS, point the new domain to this IPv4 too and keep the old DNS until migration ends. For a new VPS, install first. Verification needs one A record and no AAAA.',
    'На том же VPS укажите этот IPv4 и для нового домена, сохранив старую запись до конца перехода. Новый VPS сначала установите. Для проверки нужна одна запись A и ни одной AAAA.',
    'Şol VPS-de täze domeni hem şu IPv4 salgysyna gönükdirip, köne DNS ýazgysyny geçiş gutarýança sakla. Täze VPS bolsa, ilki gurna. Barlag üçin diňe bir A ýazgysy gerek, AAAA bolmaly däl.'],
  nodeSameHost:['Aynı alan adıyla geçiş sırasında yeni bağlantılar aksayabilir. Doğrulamadan önce DNS’i yeni IP’ye yönlendir.',
    'New connections may fail briefly while switching the same domain. Point DNS to the new IP before verification.',
    'При переносе домена возможны краткие сбои новых подключений. До проверки направьте DNS на новый IP.',
    'Şol bir domen geçirilende täze birikmeler wagtlaýyn işlemän biler. Barlagdan öň DNS-i täze IP salgysyna gönükdir.'],
  nodeDeadline:['Son geçerlilik','Valid until','Действует до','Möhleti'],
  nodeGuide:['Komutu node VPS’inde root olarak çalıştır. İstendiğinde tek kullanımlık kodu ayrı yapıştır. DNS’i ve sertifika için TCP 80’i, VPN için TCP/UDP {port} girişlerini kontrol et.',
    'Run the command as root on the node VPS. Paste the one-time code separately when prompted. Check DNS, TCP 80 for the certificate and TCP/UDP {port} for VPN.',
    'Выполните команду от root на VPS узла. Отдельно введите одноразовый код по запросу. Проверьте DNS, порт TCP 80 для сертификата и TCP/UDP {port} для VPN.',
    'Buýrugy node VPS-inde root hökmünde işlet. Soralanda bir gezeklik kody aýratyn goý. DNS-i, sertifikat üçin TCP 80 we VPN üçin TCP/UDP {port} portlaryny barla.'],
  nodeResume:['İlk bağlantı henüz gelmedi. Yeni bir kod oluşturabilirsin.','No first connection yet. You can generate a new code.','Первого подключения ещё не было. Можно создать новый код.','Ilkinji birikme ýok. Täze kod döredip bilersiň.'],
  nodeRenew:['Yeni kod oluştur','Generate new code','Создать новый код','Täze kod döret'],
  nodeReplaceCode:['Önceki kurulum kodu iptal edilecek.','The previous setup code will be invalidated.','Прежний код установки будет отозван.','Öňki gurnama kody ýatyrylar.'],
  nodeSetupRunning:['Kurulum sürüyor. Node’un ilk raporu bekleniyor.','Setup is running. Waiting for the first node report.','Установка выполняется. Ожидание первого отчёта.','Gurnama dowam edýär. Ilkinji hasabata garaşylýar.'],
  nodeTlsHelp:['İlk sertifika için e-posta istenebilir. SSL bekleniyorsa DNS’i ve TCP 80’i kontrol edip sudo any-node certificate çalıştır.','You may need an email for the first certificate. If SSL is pending, check DNS and TCP 80, then run sudo any-node certificate.','Для первого сертификата может потребоваться почта. Если SSL ожидается, проверьте DNS и TCP 80, затем выполните sudo any-node certificate.','Ilkinji sertifikat üçin e-poçta soralyp biler. SSL garaşylýan bolsa, DNS we TCP 80-i barla, soň sudo any-node certificate işlet.'],
  nodeCodeLost:['Kod tekrar gösterilemez. Kaydetmediysen aynı Node için yeni kod oluştur.',
    'The code cannot be shown again. Generate a new code for this node if you lost it.',
    'Код нельзя показать повторно. Если не сохранили его, создайте новый код для этого узла.',
    'Kod gaýtadan görkezilmeýär. Saklamadyk bolsaň, şol Node üçin täze kod döret.'],
  nodeReplaceExpired:['Bu kayıt ve kodun süresi doldu. Aynı Node için yeni kod oluştur.',
    'This registration and its code expired. Generate a new code for the same node.',
    'Срок регистрации и кода истёк. Создайте новый код для того же узла.',
    'Bu hasaba alnyşyň we koduň möhleti geçdi. Şol Node üçin täze kod döret.'],
  nodeCopyCommand:['Komutu kopyala','Copy command','Копировать команду','Buýrugy göçür'],
  nodeCopyCode:['Tek kullanımlık kodu kopyala','Copy one-time code','Копировать одноразовый код','Bir gezeklik kody göçür'],
  nodeDomainHint:['Güncel node’da bu komutla yeni alan adını sertifikaya ekle. Uygulayıp eşitledikten sonra eski adı kaldırmak için sudo any-node certificate --single çalıştır.',
    'On the updated node, add the new domain to the certificate with this command. After applying and syncing, run sudo any-node certificate --single to retire the old name.',
    'На обновлённом узле добавьте новый домен в сертификат этой командой. После применения и синхронизации удалите старое имя с помощью sudo any-node certificate --single.',
    'Täzelenen nodda bu buýruk bilen täze domeni sertifikata goş. Ulanyp, sinhronlaşdyranyňdan soň köne ady aýyrmak üçin sudo any-node certificate --single işlet.'],
  nodeAwaitApply:['DNS’i yeni IP’ye yönlendir ve sertifikayı doğrula. Aktif bağlantılar varken sunucuyu değiştirme.','Point DNS to the new IP and verify the certificate. Do not switch servers while sessions are active.','Направьте DNS на новый IP и проверьте сертификат. Не меняйте сервер при открытых сеансах.','DNS-i täze IP salgysyna gönükdirip, sertifikaty barla. Açyk sessiýalar bolsa, serweri çalyşma.'],
  nodePrepare:['Geçişi hazırla','Prepare migration','Подготовить переход','Geçişi taýýarla'],
  nodeVerify:['Doğrula ve uygula','Verify and apply','Проверить и применить','Barla we ulan'],
  nodeDiscard:['İsteği iptal et','Cancel request','Отменить запрос','Talaby ýatyr'],
  nodeSwitchNow:['Şimdi geçir','Switch now','Переключить сейчас','Häzir geçir'],
  nodeSafe:['Güvenli geçiş','Safe switch','Безопасный переход','Howpsuz geçiş'],
  nodeImmediate:['Hemen geçir','Switch now','Переключить сейчас','Derrew geçir'],
  nodeSwitchGuide:['Güvenli geçiş açık oturumların bitmesini bekler. Hemen geçersen bağlantılar kesilebilir. Her iki seçenekte de müşteri atamaları korunur.',
    'Safe switch waits for sessions to end. Switching now may interrupt connections. Both options keep customer assignments.',
    'Безопасный переход дождётся завершения сеансов. При немедленном переходе связь может прерваться. Оба варианта сохраняют назначения клиентов.',
    'Howpsuz geçiş açyk sessiýalaryň gutarmagyna garaşýar. Derrew geçilse, baglanyşyklar kesilip biler. Iki ýagdaýda-da müşderileriň serwer sazlamalary saklanar.'],
  nodeSafeConsent:['DNS ve sertifika doğrulandıktan sonra açık oturum kalmadığında geçiş yapılır. Müşteri atamaları korunur. Beklerken pencereyi açık tut. Kapatırsan otomatik geçiş durur.',
    'The switch runs when no sessions remain and DNS and certificate checks pass. Customer assignments stay in place. Keep this window open while waiting. Closing it stops the automatic switch.',
    'После завершения сеансов и проверки DNS и сертификата сервер сменится. Назначения клиентов сохранятся. Оставьте окно открытым. Закрытие окна остановит ожидание.',
    'Açyk sessiýalar gutaranda DNS we sertifikat barlanyp, geçiş amala aşyrylar. Müşderileriň serwer sazlamalary saklanar. Garaşýan wagtyň penjiräni açyk sakla. Ýapsaň, awtomatik geçiş durar.'],
  nodeSafeWaiting:['Oturumların bitmesi bekleniyor. Bu pencere açıkken geçiş otomatik yapılacak. Beklemeyi durdurmak için pencereyi kapat.',
    'Waiting for sessions to end. The switch will run automatically while this window is open. Close it to stop waiting.',
    'Ожидание завершения сеансов. Переход произойдёт автоматически, пока окно открыто. Закройте его, чтобы прекратить ожидание.',
    'Sessiýalaryň gutarmagyna garaşylýar. Penjire açyk bolsa, geçiş awtomatik amala aşyrylar. Garaşmagy bes etmek üçin penjiräni ýap.'],
  nodeImmediateConsent:['Oturumların bitmesi beklenmez. Bağlantılar kesilebilir ve müşterilerin yeniden bağlanması gerekebilir. Eski VPS’in panel erişimi iptal edilir. Eski oturumlar bir sonraki eşitlemeye kadar sürebilir. Müşteri atamaları korunur.',
    'Switch without waiting for sessions to end. Connections may drop and customers may need to reconnect. The old VPS loses panel access. Existing sessions may last until its next sync. Customer assignments stay in place.',
    'Переход без ожидания завершения сеансов. Связь может прерваться, и клиентам придётся подключиться заново. Старый VPS потеряет доступ к панели. Сеансы могут сохраняться до следующей синхронизации. Назначения клиентов сохранятся.',
    'Sessiýalaryň gutarmagyna garaşylmaz. Baglanyşyklar kesilip, müşderilere täzeden birikmek gerek bolup biler. Öňki VPS-iň panele girişi ýapylar. Öňki sessiýalar indiki sinhronlaşma çenli dowam edip biler. Müşderileriň serwer sazlamalary saklanar.'],
  nodeImmediateConfirm:['Kesintiyi kabul et ve geçir','Accept interruption and switch','Принять риск разрыва и перейти','Arakesmä razy bolup geçir'],
  nodeSafeBlocked:['Eski VPS’te hâlâ açık oturum görünüyor. Geçiş durdu. Atamaları değiştirmeden tekrar deneyebilirsin.',
    'The old VPS still shows open sessions. The switch stopped. You can try again without changing customer assignments.',
    'На старом VPS ещё есть сеансы. Переход остановлен. Повторите попытку, не меняя назначения клиентов.',
    'Öňki VPS-de heniz açyk sessiýa görünýär. Geçiş saklandy. Müşderileriň serwer sazlamalaryny üýtgetmän gaýtadan synanyşyp bilersiň.'],
  nodeOfflineHelp:['Eski VPS çevrimdışı görünüyor. Yalnızca kapalı olduğundan eminsen şimdi geçir. Müşteri atamaları korunur, eski VPS’in panel erişimi iptal edilir.',
    'The old VPS appears offline. Switch now only if you know it is powered off. Customer assignments stay in place and the old VPS loses panel access.',
    'Старый VPS не выходит на связь. Переключайтесь, только если уверены, что он выключен. Назначения клиентов сохранятся, а старый VPS потеряет доступ к панели.',
    'Öňki VPS bilen aragatnaşyk ýok. Diňe onuň öçürilendigine ynamyň bolsa, häzir geçir. Müşderiler şol bir serwere berkidilen bolup galar. Öňki VPS-iň panele girişi ýapylar.'],
  nodeOfflineConfirm:['Eski VPS kapalı, geçir','Old VPS is off, switch now','Старый VPS выключен, переключить','Öňki VPS öçürilen, geçir'],
  nodeOfflineConsent:['Eski VPS açıksa müşterilerin bağlantısı kesilebilir. DNS, sertifika ve VPN doğrulanınca eski VPS’in panel erişimi iptal edilir. Müşteri atamaları korunur.',
    'If the old VPS is still on, customers may lose their connections. After DNS, certificate and VPN checks, the old VPS loses panel access. Customer assignments stay in place.',
    'Если старый VPS включён, клиенты могут потерять соединение. После проверки DNS, сертификата и VPN старый VPS потеряет доступ к панели. Назначения клиентов сохранятся.',
    'Öňki VPS işleýän bolsa, müşderileriň baglanyşygy kesilip biler. DNS, sertifikat we VPN barlanandan soň öňki VPS-iň panele girişi ýapylar. Müşderiler şol bir serwere berkidilen bolup galar.'],
  node_offline_changed:['Sunucu durumu değişti. Geçiş yapılmadı. Kartı yenileyip tekrar kontrol et.',
    'Server status changed. No switch was made. Refresh the card and check again.',
    'Состояние сервера изменилось. Переключение отменено. Обновите карточку и проверьте ещё раз.',
    'Serweriň ýagdaýy üýtgedi. Geçiş amala aşyrylmady. Karty täzeläp, gaýtadan barla.'],
  nodeVerifyConsent:['DNS, sertifika ve VPN doğrulanırsa yeni adres etkinleşecek. Kayıtlı profil değişebilir.','The new endpoint will be used if DNS, certificate and VPN checks pass. Saved profiles may need updating.','Адрес сменится после проверки DNS, сертификата и VPN. Сохранённые профили могут потребовать обновления.','DNS, sertifikat we VPN barlaglary geçse, täze salgy işjeňleşer. Ýatda saklanan profili täzelemek gerek bolup biler.'],
  nodeDiscardHint:['Bekleyen işlem iptal edilir. Eski adres korunur. DNS değişikliklerini elle geri al.','Cancel the pending operation and keep the old address. Revert any DNS changes manually.','Запрос отменится, старый адрес сохранится. Отмените изменения DNS вручную.','Garaşylýan amal ýatyrylar, köne salgy saklanar. DNS üýtgeşmelerini eliň bilen yzyna al.'],
  nodeWaiting:['İletişim bekleniyor','Waiting for contact','Ожидание связи','Aragatnaşyga garaşylýar'],
  nodeExpired:['İstek süresi doldu','Request expired','Срок запроса истёк','Talabyň wagty gutardy'],
  node_invalid:['Node seçimini ve alanları kontrol et.','Check node selection and fields.','Проверьте выбор узлов и поля.','Node saýlawyny we meýdanlary barla.'],
  node_changed:['Kayıtlar değişti. Listeyi yeniden aç ve önizle.','Records changed. Reopen the list and preview again.','Записи изменились. Откройте список и повторите просмотр.','Ýazgylar üýtgedi. Sanawy täzeden aç we öňünden gör.'],
  node_unavailable:['Hedef node hazır değil. Durumu yenile.','Target node is not ready. Refresh its status.','Узел не готов. Обновите состояние.','Maksat node taýýar däl. Ýagdaýy täzele.'],
  node_required:['Son erişim kaldırılamaz. Önce başka bir sunucu seç.','Cannot remove the last grant. Select another server first.','Нельзя убрать последний доступ. Сначала выберите другой сервер.','Soňky rugsady aýryp bolmaz. Ilki başga serwer saýla.'],
  node_in_use:['Node kullanımda. Önce atamaları, aktif ve yedek seçimlerini kontrol et.','Node in use. Check grants, active and standby settings first.','Узел используется. Проверьте назначения, основной и резервный серверы.','Node ulanylýar. Bellemeleri we esasy hem ätiýaçlyk serwerleri barla.'],
  node_failover_required:['Genel erişime açık iki hazır node’u aktif ve yedek olarak kaydet.','Save two ready shared nodes as primary and standby.','Выберите два готовых общих узла как основной и резервный.','Umumy rugsatly iki taýýar nody esasy we ätiýaçlyk hökmünde sakla.'],
  node_maintenance_unavailable:['Bakım modu için önce node’u güncelle ve eşitlenmesini bekle.','Update the node and wait for sync before maintenance.','Перед обслуживанием обновите узел и дождитесь синхронизации.','Hyzmat tertibi üçin nody täzeläp, sinhronlaşmagyna garaş.'],
  node_setup_invalid:['Kurulum bilgilerini kontrol et.','Check setup details.','Проверьте данные установки.','Gurnama maglumatlaryny barla.'],
  node_setup_busy:['Önce bekleyen işlemi tamamla veya iptal et.','Complete or cancel the pending action first.','Завершите или отмените ожидающий запрос.','Ilki garaşylýan amaly tamamla ýa ýatyr.'],
  node_setup_stale:['İstek değişti veya süresi doldu. Kartı yenile.','Request changed or expired. Refresh the card.','Запрос изменился или истёк. Обновите карточку.','Talap üýtgedi ýa wagty gutardy. Karty täzele.'],
  node_setup_address:['Geçerli bir genel IPv4 adresi gir.','Enter a public IPv4 address.','Введите публичный IPv4.','Açyk IPv4 salgysyny giriz.'],
  node_setup_domain:['Kullanılmayan, geçerli bir alan adı gir.','Enter a valid unused domain.','Введите свободное доменное имя.','Ulanylmaýan dogry domeni giriz.'],
  node_setup_dns:['DNS’i kontrol et. Alan adı yalnızca hedef IPv4’e yönelmeli.','Check DNS. The hostname must resolve only to the target IPv4.','Проверьте DNS. Домен должен указывать только на целевой IPv4.','DNS-i barla. Domen diňe maksat IPv4 salgysyna gönükdirilmeli.'],
  node_setup_tls:['Hedef VPS’te alan adı ve sertifikayı kontrol et.','Check hostname and certificate on the target VPS.','Проверьте домен и сертификат на целевом VPS.','Maksat VPS-de domeni we sertifikaty barla.'],
  node_setup_wait:['Geçiş için doğrulama ve açık oturumların bitmesini bekle.','Wait for verification and for open sessions to end.','Дождитесь проверки и завершения активных сеансов.','Barlaga we açyk sessiýalaryň gutarmagyna garaş.'],
  node_setup_exit:['Önce bu node’u tünel çıkışından çıkar.','Remove this node as a tunnel exit first.','Сначала уберите узел из выходов туннеля.','Ilki nody tuneliň çykyşyndan aýyr.'],
  node_setup_upgrade:['Önce node yazılımını güncelle.','Update the node software first.','Сначала обновите ПО узла.','Ilki node programma üpjünçiligini täzele.'],
};
for (const [index, code] of ['tr', 'en', 'ru', 'tk'].entries()) {
  words[code] ||= {};
  for (const [key, translations] of Object.entries(managedNodeWords)) words[code][key] = translations[index];
  for (const [key, translations] of Object.entries(cardWords)) words[code][key] = translations[index];
  for (const [key, translations] of Object.entries(adguardWords)) words[code][key] = translations[index];
  for (const [key, translations] of Object.entries(sessionWords)) words[code][key] = translations[index];
  for (const [key, translations] of Object.entries(backupSummaryWords)) words[code][key] = translations[index];
  for (const [key, translations] of Object.entries(migrationWords)) words[code][key] = translations[index];
  for (const [key, translations] of Object.entries(tunnelDiagnosticWords)) words[code][key] = translations[index];
  for (const [key, translations] of Object.entries(monitorWords)) words[code][key] = translations[index];
}
let nodeRouting = null;
let tunnelMetrics = new Map();
let tunnelRecheckVersion = 0;
let checkingTunnel = null;
let recoveringTunnel = null;
let recoveryReceipt = null;
let previousCards = '';
let keyBusy = false;
let nodeRequest = null;
let nodeMutation = false;
let nextNodePoll = 0;
let diagnosticTargets = null;
let selectedDiagnosticTarget = 'local';
let gatewayMeasurement = null;
let diagnosticTargetRequest = null;
let speedPollTarget = null;
const panelLanguage = code => ['tr','tk','ru','en'].includes(code) ? code : 'tr';
let language = panelLanguage(localStorage.getItem('oc-language'));
const refreshChoices = [0,5,15,30,60];
let customerRefreshSeconds = Number(localStorage.getItem('oc-customer-refresh') ?? '15');
if (!refreshChoices.includes(customerRefreshSeconds)) customerRefreshSeconds = 15;
let customerRefreshTimer = null;
const customerPageSizes = [10,25,50,100];
let customerPageSize = Number(localStorage.getItem('oc-customer-page-size') || '10');
if (!customerPageSizes.includes(customerPageSize)) customerPageSize = 10;
let customerPage = 1;
const t = (key) => (words[language] && words[language][key]) || words.tr[key] || key;
const fill = (key, values = {}) => Object.entries(values).reduce((text, [name, value]) => text.replaceAll(`{${name}}`, value), t(key));
const locale = () => ({ tr:'tr-TR', tk:'tk-TM', ru:'ru-RU', en:'en-US' }[language] || 'tr-TR');

function applyLanguage() {
  document.documentElement.lang = language;
  document.querySelectorAll('[data-i18n]').forEach((node) => { node.textContent = t(node.dataset.i18n); });
  document.querySelectorAll('[data-i18n-placeholder]').forEach((node) => { node.placeholder = t(node.dataset.i18nPlaceholder); });
  $('#language-select').value = language;
  $('.customer-page-navigation').setAttribute('aria-label', t('customerPages'));
  $('#update-progress').setAttribute('aria-label', t('updateProgress'));
  $('#copy-shared-profile').title = t('copySharedSetup');
  $('#copy-shared-profile').setAttribute('aria-label', t('copySharedSetup'));
  $('#refresh-nodes').title = t('refresh');
  $('#refresh-nodes').setAttribute('aria-label', t('refresh'));
  $('#refresh-customers').title = t('refreshCustomers');
  $('#refresh-customers').setAttribute('aria-label', t('refreshCustomers'));
  $('#view-title').textContent = t(viewTitles[document.body.dataset.view] || 'overview');
  settingSearch.setAttribute('aria-label', t('findSetting'));
  searchSettings();
  const theme = document.body.dataset.theme;
  $('#theme-toggle').querySelector('span').textContent = theme === 'dark' ? t('lightTheme') : t('darkTheme');
  if (cachedState) renderState(cachedState);
  if (cachedSnapshots) renderSnapshots(cachedSnapshots);
  renderStorage();
  renderMigrationReview();
  renderRefreshMenu();
  labelPresenceButtons();
  renderUpdate();
  renderDiagnostics();
  renderHealth();
  renderDiagnosticTargets();
  renderNodes();
  renderTunnel();
}

const toast = (message, error = false) => {
  const el = $('#toast');
  el.textContent = message;
  el.classList.toggle('error', error);
  el.classList.add('show');
  clearTimeout(el.hideTimer);
  el.hideTimer = setTimeout(() => el.classList.remove('show'), 3500);
};

const localPreviewCodes = new Set(['device_local_config', 'device_local_inventory', 'device_local_transition']);

async function api(path, method = 'GET', body, {customerRef, signal, snapshot, deferService} = {}) {
  const response = await fetch(path, {
    method, signal, cache: 'no-store',
    ...(customerRef ? {redirect:'error', mode:'same-origin'} : {}),
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, ...(customerRef ? {'X-Customer-Ref':customerRef} : {}),
      ...(snapshot?.tag ? {'If-None-Match':snapshot.tag} : {}),
      ...(deferService ? {'X-Panel-View':'customers'} : {}) },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  if (snapshot && response.status === 304 && snapshot.tag) return null;
  if (snapshot) snapshot.tag = response.headers.get(path === '/api/state' ? 'X-Customer-ETag' : 'ETag');
  const data = await response.json().catch(() => ({ error: 'Unexpected server response.' }));
  if (response.status === 400 && data.code === 'invalid_csrf') { location.reload(); throw new Error(t('sessionRefreshed')); }
  if (response.status === 401) { location.href = '/login'; throw new Error(data.error || 'Session expired.'); }
  if (!response.ok && path === '/api/admin/password' && ['admin_password_policy','admin_password_current','admin_password_busy'].includes(data.code)) {
    throw new Error(t(data.code));
  }
  if (!response.ok && data.code === 'node_usage_unreadable') throw new Error(t('nodeUsageUnreadable'));
  if (!response.ok && data.code === 'customer_changed') throw Object.assign(new Error(t('deleteRefresh')), {code:data.code});
  if (response.status === 400 && path.endsWith('/device-login') && body?.action === 'preview' && localPreviewCodes.has(data.code)) {
    throw Object.assign(new Error(t(data.code)), {code:data.code});
  }
  if (!response.ok && path === '/api/settings/expiry-retention') {
    throw Object.assign(new Error(t(data.code === 'retention_changed' ? 'retentionChanged' : 'retentionFailed')), {code:data.code});
  }
  if (!response.ok && path === '/api/management81') {
    throw Object.assign(new Error(data.error || 'management_failed'), {code:data.code || 'management_failed'});
  }
  if (!response.ok && data.code === 'expiry_changed') throw new Error(t('expiryChanged'));
  if (response.status === 409 && data.code === 'tunnel_review' && data.review_required) {
    throw new Error(t('tunnel_changed'));
  }
  if (!response.ok && data.code === 'expiry_range') throw new Error(t('expiryRange'));
  const reason = data.code || data.error;
  if (!response.ok && path === '/api/servers/conversion-code') {
    const key = typeof reason === 'string' && reason.startsWith('conversion_') && Object.hasOwn(cardWords,reason)
      ? reason : 'conversion_unavailable';
    throw new Error(t(key));
  }
  if (!response.ok && typeof reason === 'string' && reason.startsWith('node_') && Object.hasOwn(managedNodeWords,reason)) {
    throw Object.assign(new Error(t(reason)), {code:reason});
  }
  if (!response.ok && typeof reason === 'string' && reason.startsWith('health_') && Object.hasOwn(monitorWords, reason)) {
    throw Object.assign(new Error(t(reason)), {code:reason});
  }
  if (!response.ok && typeof reason === 'string' && reason.startsWith('limit_') && Object.hasOwn(sessionWords, reason)) {
    throw Object.assign(new Error(t(reason)), {code:reason});
  }
  if (!response.ok && typeof reason === 'string' && /^(tunnel|capacity|move)_/.test(reason) && Object.hasOwn(tunnelDiagnosticWords, reason)) {
    throw Object.assign(new Error(t(reason)), {code:reason});
  }
  if (!response.ok) throw new Error(data.code === 'subscription_not_configured' ? t('subscriptionRequired') : data.error || 'Request failed.');
  return data;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;' }[char]));
}

const customerActionIcons = {
  'device-login':'<path d="M12 2 3 6v6q0 6 9 10 9-4 9-10V6zM8 12l3 3 5-6"/>',
  'server-move':'<path d="M3 7h17m-5-5 5 5-5 5m6 5H4m5 5-5-5 5-5"/>',
  'cancel-move':'<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6m-6 0 6-6"/>',
  nodes:'<rect x="3" y="3" width="18" height="7" rx="2"/><rect x="3" y="14" width="18" height="7" rx="2"/><path d="M7 6.5h1M7 17.5h1M12 6.5h5M12 17.5h5"/>',
  pin:'<path d="M14 3l7 7-3 1-4 4-1 5-9-9 5-1 4-4zM8 16l-5 5"/>',
  pencil:'<path d="M16 4a3 3 0 0 1 4 4L8 20l-5 1 1-5zM14 6l4 4"/>',
  controls:'<path d="M3 7h3m5 0h10M3 17h10m5 0h3"/><circle cx="8.5" cy="7" r="2.5"/><circle cx="15.5" cy="17" r="2.5"/>',
  tunnel:'<rect x="3" y="3" width="18" height="7" rx="2"/><rect x="3" y="14" width="18" height="7" rx="2"/><path d="M7 6.5h1M7 17.5h1M12 10v4"/>',
  qr:'<rect x="3" y="3" width="6" height="6" rx=".7"/><rect x="15" y="3" width="6" height="6" rx=".7"/><rect x="3" y="15" width="6" height="6" rx=".7"/><path d="M12 3v6m0 3h4v4h5m-9 5v-5m4 5h5v-2m0-7h-2M3 12h6"/>',
  clients:'<rect x="5" y="2.5" width="11" height="19" rx="2"/><path d="M9 18h3m7-12v11"/>',
  'copy-setup':'<path d="M10 13a5 5 0 0 0 7.1 0l3-3a5 5 0 0 0-7.1-7.1l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.1 0l-3 3A5 5 0 0 0 11 21.1l1.7-1.7"/>',
  disable:'<path d="M10 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4"/><path d="M16 16l5-5-5-5M21 11H9"/>',
  enable:'<path d="M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4"/><path d="M8 16l-5-5 5-5M3 11h12"/>',
  expiry:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18M12 13v5M9.5 15.5h5"/>',
  limit:'<rect x="6" y="2.5" width="12" height="19" rx="2"/><path d="M10 18h4"/>',
  disconnect:'<path d="M8 7v5a4 4 0 0 0 8 0V7"/><path d="M12 2v5M4 20l16-16"/>',
  password:'<circle cx="8" cy="15" r="4"/><path d="m11 12 9-9 2 2-2 2 2 2-3 3-2-2-3 3"/>',
  delete:'<path d="M3 6h18M8 6V4h8v2m3 0-1 14H6L5 6m4 4v6m6-6v6"/>',
  more:'<circle cx="12" cy="5" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="12" cy="19" r="1"/>',
  inspect:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.5"/>',
};

function customerActionIcon(action) {
  return `<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${customerActionIcons[action] || ''}</svg>`;
}

function dateText(value, options = { dateStyle: 'medium' }) {
  if (!value) return t('unlimitedDate');
  const date = new Date(value * 1000);
  if (Number.isNaN(date.getTime())) return t('unknown');
  // Call sites use a small fixed set of formats. Keep only the format, never the value.
  const formats = customerFormats().dates;
  const key = JSON.stringify(options);
  if (!formats.has(key)) formats.set(key, new Intl.DateTimeFormat(locale(), options));
  return formats.get(key).format(date);
}

const accountWords = {
  linkTitle107:['Abonelikten telefon sertifikası','Phone certificates by subscription','Сертификаты через подписку','Abuna arkaly telefon şahadatnamasy'],
  linkScope107:['Mevcut ve yeni müşteriler Cisco için kendi abonelik bağlantısından telefon ekleyebilir. Userrtm hesabının ayrı izni korunur.',
    'Existing and future customers can enroll phones for Cisco from their own subscription links. Userrtm keeps its separate permission.',
    'Текущие и новые клиенты могут добавить телефон для Cisco по своей ссылке подписки. Для Userrtm сохраняется отдельное разрешение.',
    'Öňki we täze müşderiler öz abuna salgysy arkaly Cisco üçin telefon goşup biler. Userrtm hasabynyň aýratyn rugsady saklanýar.'],
  linkRead107:['Durumu kontrol et','Check status','Проверить статус','Ýagdaýy barla'],
  linkOn107:['Bağlantıyla kayıt açık','Link enrollment is on','Регистрация по ссылке включена','Salgy arkaly ýazgy açyk'],
  linkOff107:['Bağlantıyla kayıt kapalı','Link enrollment is off','Регистрация по ссылке отключена','Salgy arkaly ýazgy ýapyk'],
  linkEnable107:['Mevcut ve yeni müşterilere aç','Enable for existing and future customers','Включить для текущих и новых клиентов','Öňki we täze müşderiler üçin aç'],
  linkDisable107:['Yeni telefon kaydını kapat','Disable new phone enrollment','Отключить регистрацию новых телефонов','Täze telefon ýazgysyny ýap'],
  linkWarn107:['Her müşterinin kişisel bağlantısını bilen herkes o hesaba VPN parolası girmeden telefon ekleyebilir. Süresi bitmiş veya durdurulmuş hesaplar kapalı kalır.',
    'Anyone with a customer’s private link can add a phone to that account without the VPN password. Expired and suspended accounts stay inactive.',
    'Любой владелец личной ссылки клиента сможет добавить телефон к его аккаунту без пароля VPN. Приостановленные и просроченные аккаунты останутся неактивными.',
    'Müşderiniň şahsy salgysyny bilýän her kim VPN parolyny girizmezden şol hasaba telefon goşup biler. Möhleti gutaran we togtadylan hasaplar ýapyk galar.'],
  linkError107:['Durum doğrulanamadı. Tekrar kontrol et.','Could not verify the status. Check again.','Не удалось подтвердить статус. Проверьте ещё раз.','Ýagdaýy tassyklap bolmady. Gaýtadan barlaň.'],
  pilotOn:['Bağlantıyla sertifika kaydını aç','Enable certificate enrollment by link','Разрешить выпуск сертификатов по ссылке','Salgy bilen sertifikat ýazgysyny aç'],
  pilotOff:['Bağlantıyla yeni kaydı kapat','Disable new enrollment by link','Отключить новые регистрации по ссылке','Salgy bilen täze ýazgyny ýap'],
  pilotConfirm:['Kişisel abonelik bağlantısına sahip herkes VPN parolası girmeden yeni telefon sertifikası alabilir. İzni kapatana kadar bu hesapta geçerlidir.',
    'Anyone with the private subscription link can enroll new phones without the VPN password until you turn this permission off for this account.',
    'Любой владелец личной ссылки сможет добавлять телефоны без пароля VPN, пока вы не отключите это разрешение для данной учётной записи.',
    'Bu hasapda rugsady ýapýançaňyz, şahsy abuna salgysy bolan her kim VPN parolyny girizmezden täze telefon sertifikatyny alyp biler.'],
  pilotKeep:['Kayıtlı telefonlar ve bağlantılar korunur. Sunucular yeniden başlatılmaz.',
    'Existing phones and connections are preserved. No server restarts.',
    'Зарегистрированные телефоны и подключения сохранятся. Серверы не перезапускаются.',
    'Hasaba alnan telefonlar we birikmeler saklanýar. Serwerler täzeden işledilmeýär.'],
  deviceCertificates:['Sertifikalar','Certificates','Сертификаты','Sertifikatlar'],
  deviceTitle98:['Parolasız giriş','Passwordless access','Вход без пароля','Parolsyz giriş'],
  deviceHow98:['Yalnızca müşteri hazırken aç. Kişisel Cisco kurulum sayfasında 10 dakika içinde bir cihaz kaydedilebilir. Sayfa artık VPN parolasını göstermez.','Open only when the customer is ready. Register one device on the personal Cisco setup page within 10 minutes. The page will stop showing the VPN password.','Откройте доступ, когда клиент готов. На личной странице Cisco можно зарегистрировать одно устройство за 10 минут. Пароль VPN больше не будет отображаться.','Müşderi taýýar bolanda açyň. Şahsy Cisco sahypasynda 10 minutda bir enjam bellige alnyp bilner. VPN paroly mundan beýläk görkezilmez.'],
  deviceAllow98:['10 dakikalık izin ver','Allow for 10 minutes','Разрешить на 10 минут','10 minut rugsat ber'],
  deviceWait98:[
    'Cihaz kaydı için etkin bir hesap ve en az bir hazır sunucu gerekir.',
    'Device registration requires an active account and at least one ready server.',
    'Для регистрации устройства нужна активная учётная запись и хотя бы один готовый сервер.',
    'Enjamy hasaba almak üçin işjeň hasap we azyndan bir taýýar serwer gerek.'],
  deviceAllowed98:['Tek kayıt için son saat','One registration allowed until','Одна регистрация до','Bir enjam üçin soňky wagt'],
  deviceCancel98:['İzni kapat','Close enrollment','Закрыть регистрацию','Rugsady ýap'],
  deviceRegistered14:['Kayıtlı sertifika sayısı','Registered certificates','Число зарегистрированных сертификатов','Hasaba alnan sertifikatlaryň sany'],
  deviceConcurrent14:['Aynı anda bağlantı sınırı','Simultaneous connection limit','Лимит одновременных подключений','Bir wagtda birikmeleriň çägi'],
  deviceDirect15:[
    'Abonelik bağlantısını gizli tut. Bağlantıya sahip herkes VPN parolası veya yönetici onayı olmadan sertifika oluşturabilir. Mevcut kayıtlar korunur.',
    'Keep the subscription link private. Anyone with the link can create certificates without a VPN password or admin approval. Existing records are preserved.',
    'Храните ссылку на подписку в секрете. Любой, у кого есть ссылка, может создать сертификат без пароля VPN и одобрения администратора. Прежние записи сохранятся.',
    'Abuna salgysyny gizlin saklaň. Salgyny alan her bir adam VPN parolyny girizmezden we administratoryň rugsadyny almazdan sertifikat döredip biler. Öňki ýazgylar saklanýar.'],
  deviceSelfService14:[
    'Müşteri abonelik sayfasında VPN parolasıyla sertifika oluşturabilir. Yönetici onayı gerekmez. Mevcut kayıtlar korunur.',
    'Customers can use their VPN password to create certificates on their subscription page without admin approval. Existing records are preserved.',
    'Клиент может создать сертификат на странице подписки с помощью пароля VPN без одобрения администратора. Прежние записи сохранятся.',
    'Müşderi abuna sahypasynda VPN parolyny ulanyp, administratoryň rugsadyny almazdan sertifikat döredip biler. Öňki ýazgylar saklanýar.'],
  deviceReload13:['Listeyi yenile','Refresh list','Обновить список','Sanawy täzele'],
  deviceReplaceOpened13:['Seçili cihaz için sertifika yenileme izni açıldı','Certificate renewal allowed for the selected device','Разрешено обновление сертификата выбранного устройства','Saýlanan enjamyň sertifikatyny täzelemäge rugsat berildi'],
  deviceReplaced13:['Seçili cihazın sertifikası yenilendi','Certificate renewed for the selected device','Сертификат выбранного устройства обновлён','Saýlanan enjamyň sertifikaty täzelendi'],
  deviceUntil98:['Geçerlilik sonu','Valid until','Действует до','Möhleti'],
  deviceRevoke98:['Sertifikayı iptal et','Revoke certificate','Отозвать сертификат','Sertifikaty ýatyr'],
  deviceRevInfo98:['İptal, bu sertifikayla yeni girişleri engeller. Açık oturumlar ve parola ile giriş korunur.','Revocation blocks new sign-ins with this certificate. Existing sessions and password access remain available.','Отзыв блокирует новые входы с этим сертификатом. Текущие сеансы и вход по паролю сохраняются.','Ýatyrmak bu sertifikat bilen täze girişi saklaýar. Açyk sessiýalar we parolly giriş saklanýar.'],
  deviceReadFailed98:['İşlem doğrulanamadı. Cihaz listesini yeniden aç.','Could not confirm. Reopen the device list.','Не удалось подтвердить. Откройте список заново.','Tassyklap bolmady. Sanawy täzeden açyň.'],
  deviceReady99:['Hazır sunucular','Ready servers','Готовые серверы','Taýýar serwerler'],
  deviceOnline99:['Hazır','Ready','Готов','Taýýar'],
  deviceOff99:['Henüz etkin değil','Not enabled yet','Пока не включено','Entek işjeň däl'],
  deviceUpgrade99:['Node ajanını güncelle','Update the Node agent','Обновите агент Node','Node agentini täzeläň'],
  deviceCheck99:['Durumu ve eşitlemeyi kontrol et','Check status and sync','Проверьте состояние и синхронизацию','Ýagdaýy we sinhronlaşmagy barlaň'],
  deviceError99:['Etkinleştirilemedi','Activation failed','Не удалось включить','Işjeňleşdirip bolmady'],
  oneIdle105:['Boşken hazırla','Prepare when idle','Включить без сеансов','Boşanda taýýarla'],
  oneWait105:['Bu Node’un boşalması bekleniyor','Waiting for this Node to be idle','Ожидание освобождения узла','Şu Node-yň boşamagyna garaşylýar'],
  oneConfirm105:[
    'Yalnız bu Node için 24 saat beklenir. VPN hizmeti ancak açık oturum kalmadığında yeniden başlar. Yeni bağlantılar kısa süre bekleyebilir.',
    'Wait up to 24 hours for this Node only. Its VPN service will restart only when no sessions remain. New connections may briefly wait.',
    'Ожидание до 24 часов только для этого узла. Служба VPN перезапустится без активных сеансов. Новые подключения могут ненадолго задержаться.',
    'Diňe şu Node üçin 24 sagada çenli garaşylýar. VPN hyzmaty diňe açyk seans galmadyk wagty gaýtadan başlar. Täze birikmeler biraz garaşyp biler.'],
  autoNodesEnable:['Boş Node’ları otomatik hazırla','Prepare idle Nodes automatically','Готовить свободные узлы автоматически','Boş Node-lary awtomatik taýýarla'],
  autoNodesDisable:['Otomatik hazırlığı durdur','Stop automatic preparation','Остановить автоподготовку','Awtomatik taýýarlygy duruz'],
  autoNodesInfo:['Bu hesabın mevcut ve gelecekteki yetkili Node’larında sertifikalı giriş yalnız boşken hazırlanır. İlk etkinleştirme ilgili VPN hizmetini yeniden başlatır. Ana VPN ve tüneller kapsam dışıdır.','Prepare certificate sign-in only on idle Nodes assigned to this account, including future ones. First activation restarts that VPN service. Excludes the main VPN and tunnels.','Вход по сертификату готовится только на свободных узлах аккаунта, включая будущие. Первая активация перезапускает службу VPN. Основной VPN и туннели исключены.','Şu hasaba degişli häzirki we geljekki Node-larda sertifikat bilen giriş diňe boş wagty taýýarlanýar. Ilkinji işjeňleşdirme şol VPN hyzmatyny täzeden başladýar. Esasy VPN we tuneller girmeýär.'],
  autoNodesStopInfo:['Yeni otomatik hazırlık istekleri durur. Gönderilen istekler, açık bağlantılar ve mevcut sertifikalar korunur.','Stop new requests. Already dispatched jobs, active sessions and certificates are preserved.','Новых запросов не будет. Отправленные запросы, подключения и сертификаты сохранятся.','Täze haýyşlar duruzylýar. Iberilen işler, birikmeler we sertifikatlar saklanýar.'],
  deviceOther99:['Başka bir hesap için etkinleştirme bekliyor. Tamamlanınca yenile.','Another account has an activation in progress. Refresh when it finishes.','Для другой учётной записи идёт активация. После завершения обновите список.','Başga bir hasap üçin işjeňleşdirme garaşylýar. Tamamlananda täzeläň.'],
  deviceSchedule99:['Boşken etkinleştir','Enable when idle','Включить без активных сеансов','Boş wagty işjeňleşdir'],
  deviceUnschedule99:['Başlamamış işlemleri durdur','Stop unstarted tasks','Остановить незапущенные задания','Başlamadyk işleri duruz'],
  deviceScheduled99:['Sunucular boşken parolasız girişin açılması planlandı','Passwordless access scheduled for idle servers','Запланировано включение входа без пароля после завершения сеансов','Serwerler boşanda parolsyz girişi açmak meýilleşdirildi'],
  deviceUnscheduled99:['Parolasız giriş için bekleyen etkinleştirmeler durduruldu','Pending passwordless access activations stopped','Ожидающие задания для входа без пароля остановлены','Parolsyz giriş üçin garaşýan işler duruzyldy'],
  deviceUntil99:['Sunucuların boşalması bekleniyor. Son tarih','Waiting for idle servers until','Ожидание свободных серверов до','Serwerleriň boşamagyna garaşylýan wagt'],
  deviceFailed99:['En az bir sunucuda etkinleştirme tamamlanamadı. Tekrar planlamadan önce sunucu durumunu kontrol et.','Activation failed on at least one server. Check server status before scheduling again.','Не удалось включить вход на одном или нескольких серверах. Перед повторным запуском проверьте их состояние.','Iň azyndan bir serwerde işjeňleşdirip bolmady. Gaýtadan meýilleşdirmezden öň serweriň ýagdaýyny barlaň.'],
  deviceWindow99:['Sunucuların boşalması için 24 saat beklenir.','Servers have 24 hours to become idle.','Система ждёт освобождения серверов до 24 часов.','Serwerleriň boşamagyna 24 sagat garaşylýar.'],
  deviceConfirm99:[
    'Önümüzdeki 24 saat içinde her sunucuda ilk etkinleştirme için VPN servisi yalnızca açık oturum kalmadığında yeniden başlar. Yeni bağlantılar kısa süre bekleyebilir. Tüm hesapların parola ile girişi ve sunucu atamaları korunur. Telefon kaydı için ayrıca izin gerekir.',
    'Over the next 24 hours, each server will restart its VPN service for initial activation only when no sessions are open. New connections may briefly wait. All accounts keep password access and server assignments. Phone enrollment requires separate approval.',
    'В ближайшие 24 часа для первого включения каждый сервер перезапустит службу VPN только при отсутствии активных сеансов. Новые подключения могут ненадолго задержаться. Вход по паролю и назначения серверов сохранятся для всех аккаунтов. Для регистрации телефона нужно отдельное разрешение.',
    'Indiki 24 sagadyň dowamynda her serwerde VPN hyzmaty ilkinji gezek işjeňleşdirmek üçin diňe açyk seans galmadyk wagty gaýtadan başlar. Täze birikmeler biraz garaşyp biler. Ähli hasaplaryň parolly girişi we bellenen serwerleri saklanar. Telefony hasaba almak üçin aýratyn rugsat gerek.'],
  deviceConfirm14:[
    'Önümüzdeki 24 saat içinde her sunucuda ilk etkinleştirme için VPN servisi yalnızca açık oturum kalmadığında yeniden başlar. Yeni bağlantılar kısa süre bekleyebilir. Tüm hesapların parola ile girişi ve sunucu atamaları korunur.',
    'Over the next 24 hours, each server will restart its VPN service for initial activation only when no sessions are open. New connections may briefly wait. All accounts keep password access and server assignments.',
    'В ближайшие 24 часа для первого включения каждый сервер перезапустит службу VPN только при отсутствии активных сеансов. Новые подключения могут ненадолго задержаться. Вход по паролю и назначения серверов сохранятся для всех аккаунтов.',
    'Indiki 24 sagadyň dowamynda her serwerde VPN hyzmaty ilkinji gezek işjeňleşdirmek üçin diňe açyk seans galmadyk wagty gaýtadan başlar. Täze birikmeler biraz garaşyp biler. Ähli hasaplaryň parolly girişi we bellenen serwerleri saklanar.'],
  deviceStop99:['Başlayan veya Node’a gönderilen işlemler devam eder. Hazır sunucularda parolasız giriş açık kalır.','Activations already started or sent to a Node will continue. Passwordless access stays enabled on ready servers.','Запущенные или отправленные на Node задания продолжатся. Вход без пароля на готовых серверах останется включённым.','Başlanan ýa-da Node-a iberilen işler dowam eder. Taýýar serwerlerde parolsyz giriş açyk galar.'],
  deviceNow100:['Şimdi etkinleştir','Enable now','Включить сейчас','Häzir işjeňleşdir'],
  deviceCount100:['Açık oturum sayısı · {n}','Open sessions · {n}','Активные сеансы · {n}','Açyk seanslar · {n}'],
  deviceRestart100:[
    'Parolasız giriş için bu sunucunun VPN hizmeti yeniden başlar. Yeni bağlantılar kısa süre bekleyebilir. Cihaz kaydı için ayrıca izin gerekir.',
    'Enabling passwordless access restarts the VPN service on this server. New connections may briefly wait. Device registration requires separate approval.',
    'Для входа без пароля служба VPN на этом сервере перезапустится. Новые подключения могут ненадолго задержаться. Регистрация устройства требует отдельного разрешения.',
    'Parolsyz giriş üçin bu serwerde VPN hyzmaty täzeden başlar. Täze birikmeler biraz garaşyp biler. Enjamy hasaba almak üçin aýratyn rugsat gerek.'],
  deviceRestart14:[
    'Parolasız giriş için bu sunucunun VPN hizmeti yeniden başlar. Yeni bağlantılar kısa süre bekleyebilir.',
    'Enabling passwordless access restarts the VPN service on this server. New connections may briefly wait.',
    'Для входа без пароля служба VPN на этом сервере перезапустится. Новые подключения могут ненадолго задержаться.',
    'Parolsyz giriş üçin bu serwerde VPN hyzmaty täzeden başlar. Täze birikmeler biraz garaşyp biler.'],
  deviceRemote100:['Node isteği bir sonraki eşitlemede alır.','The Node receives the request at its next sync.','Node получит запрос при следующей синхронизации.','Node haýyşy indiki sinhronlaşmada alar.'],
  deviceReview100:['Kesintiyi incele','Review interruption','Проверить последствия','Kesilmäni gözden geçir'],
  deviceWarn100:['VPN bağlantıları kesilecek','VPN connections will drop','Соединения VPN будут прерваны','VPN birikmeleri kesiler'],
  deviceImpact100:[
    'Bu sunucuda diğer müşteriler dahil {n} açık oturum kesilecek. Yeniden bağlanmak gerekebilir. Kesintiyi önlemek için vazgeç ve sunucunun boşalmasını bekle.',
    'This will disconnect {n} sessions on this server, including those of other customers. They may need to reconnect. To avoid interruption, cancel and wait until the server is idle.',
    'На сервере прервутся сеансы, в том числе у других клиентов. Всего сеансов · {n}. Может потребоваться повторное подключение. Чтобы избежать разрыва, отмените действие и дождитесь завершения сеансов.',
    'Bu serwerde beýleki müşderileriň hem gatnaşmagynda {n} açyk seans kesiler. Täzeden birikmek gerek bolup biler. Kesilmäniň öňüni almak üçin ýatyryň we serweriň boşamagyna garaşyň.'],
  deviceInterrupt100:['{n} oturumu kes ve etkinleştir','Disconnect {n} and enable','Прервать сеансы ({n}) и включить','{n} seansy kes we işjeňleşdir'],
  deviceRunning100:['Etkinleştirme sonucu bekleniyor','Awaiting activation result','Ожидается результат активации','Işjeňleşdirmegiň netijesine garaşylýar'],
  deviceCheckTime100:['Oturumlar değişmezse onay için 60 saniyen var.','Confirm within 60 seconds. Sessions must stay unchanged.','Подтвердите в течение 60 секунд. Сеансы не должны измениться.','Seanslar üýtgemese, 60 sekuntda tassyklaň.'],
  deviceLocalReview106:[
    'Giriş yapmaya çalışanlar da bu sayıya dahil. 60 saniye içinde onayla. Tek bir oturum bile değişirse işlem iptal edilir.',
    'The total includes users signing in. Confirm within 60 seconds. Any session change cancels activation.',
    'Учтены и те, кто сейчас входит в систему. Подтвердите в течение 60 секунд. Любое изменение сеансов отменит активацию.',
    'Häzir ulgama girýänler hem hasaba alyndy. 60 sekuntda tassyklaň. Bir seans üýtgese-de, işjeňleşdirme ýatyrylýar.'],
  device_local_config:[
    'Ana VPN’in mevcut sertifika ayarları uyumsuz. Ayarlar değiştirilmedi.',
    'The current certificate settings on the main VPN are incompatible. They were left unchanged.',
    'Текущие настройки сертификатов основного VPN несовместимы. Они остались без изменений.',
    'Esasy VPN-iň häzirki sertifikat sazlamalary gabat gelmeýär. Sazlamalar üýtgedilmedi.'],
  device_local_inventory:[
    'Ana VPN’de oturum sayısı veya durumu doğrulanamadı. Listeyi yenile ve tekrar dene.',
    'The session count or status on the main VPN could not be verified. Refresh the list and try again.',
    'Не удалось проверить число или состояние сеансов основного VPN. Обновите список и повторите попытку.',
    'Esasy VPN-däki seanslaryň sanyny ýa-da ýagdaýyny barlap bolmady. Sanawy täzeläp, gaýtadan synanyşyň.'],
  device_local_transition:[
    'Ana VPN’de bekleyen bir bakım işlemi var. Bitince tekrar dene.',
    'Maintenance is pending on the main VPN. Try again when it finishes.',
    'На основном VPN ожидается обслуживание. Повторите попытку после его завершения.',
    'Esasy VPN-de tehniki hyzmat garaşylýar. Ol gutarandan soň gaýtadan synanyşyň.'],
  deviceRequested100:['Parolasız giriş için anında etkinleştirme istendi','Immediate passwordless activation requested','Запрошено немедленное включение входа без пароля','Parolsyz girişi derrew işjeňleşdirmek soraldy'],
  devicePartial101:[
    'Hazır sunucularda sertifikayla giriş yapabilirsin. Diğerlerinde şimdilik parolanı kullan. Onlar da hazır olduğunda aynı sertifika geçerli olacak.',
    'Use your certificate on ready servers. For the others, use your password until they are ready. The same certificate will work there too.',
    'На готовых серверах можно войти по сертификату. На остальных пока используйте пароль. Когда они будут готовы, подойдёт тот же сертификат.',
    'Taýýar serwerlerde sertifikat bilen girip bilersiňiz. Beýleki serwerlerde häzirlikçe parolyňyzy ulanyň. Olar hem taýýar bolanda şol sertifikat bilen girip bilersiňiz.'],
  deviceRetry100:['Etkinleştirme doğrulanamadı. Sunucuyu ve oturum sayısını tekrar kontrol et.','Activation could not be confirmed. Recheck the server and session count.','Не удалось подтвердить активацию. Проверьте сервер и число сеансов ещё раз.','Işjeňleşdirme tassyklanmady. Serweri we seans sanyny gaýtadan barlaň.'],

  accountRestoredG1:['Müşteri geri yüklendi','Customer restored','Клиент восстановлен','Müşderi dikeldildi'],
  accountPurgedG1:['Müşteri kaydı kalıcı olarak silindi','Customer record permanently deleted','Запись клиента удалена навсегда','Müşderiniň ýazgysy hemişelik pozuldy'],
  accountBatchG1:['Toplu müşteri işlemi','Bulk customer action','Групповая операция с клиентами','Müşderiler bilen köpçülikleýin amal'],
  customerQuery:['Ad, not, grup, bayi','Name, note, group, dealer','Имя, заметка, группа, дилер','At, bellik, topar, diler'],
  customerFavorites:['★ Favoriler','★ Favorites','★ Избранные','★ Halanlarym'],
  customerStar:['Bu tarayıcıda favorilere ekle','Favorite in this browser','В избранное в этом браузере','Bu brauzerde halanlaryma goş'],
  customerUnstar:['Favorilerden çıkar','Remove favorite','Убрать из избранного','Halanlarymdan aýyr'],
  customerStarTemporary:['Favori tercihi yalnızca bu sekmede geçerli.','This favorite setting applies only in this tab.','Выбор сохранён только для этой вкладки.','Saýlaw diňe şu goýmada saklandy.'],
  customerInactive:['7+ gündür çevrimdışı','Offline 7+ days','Не в сети 7+ дней','7+ gün birikmedikler'],
  customerInactiveHint:['Son ayrılışı doğrulanan aktif hesaplar. Eksik ve eski ölçümler gösterilmez.','Active accounts with a confirmed last disconnect. Missing or stale samples are excluded.','Активные учётные записи с известным временем отключения. Неполные и устаревшие данные исключены.','Soňky aýrylan wagty belli bolan işjeň hasaplar. Doly däl we köne maglumatlar görkezilmeýär.'],
  customerTrafficSort:['En çok veri kullananlar önce','Most traffic first','Сначала с наибольшим трафиком','Iň köp trafik ulananlar ilki'],
  customerTermLeft:['Kalan {time}','{time} left','Осталось {time}','Galan wagt {time}'],
  customerLinkShort:['Link','Link','Ссылка','Salgy'],
  customerClientsShort:['Cihaz','Devices','Устр.','Enjam'],
  customerBytesShort:['Trafik','Traffic','Трафик','Trafik'],
  customerMoreShort:['Diğer','More','Ещё','Başga'],
  customerInfo:['Müşteri ayrıntıları','Customer details','Сведения о клиенте','Müşderi maglumatlary'],
  customerQuickTitle:['Hızlı uzat · dokununca kaydeder','Quick extension · tap to save','Продлить в одно касание','Çalt uzalt · basanyňda saklanar'],
  customerQuickDays:['+{days} gün','+{days} days','+{days} дн.','+{days} gün'],
  generateCredentials:['Ad ve şifre üret','Generate both','Создать логин и пароль','At we parol döret'],
  credentialFailed:['Giriş bilgileri oluşturulamadı. Tekrar dene.','Could not generate credentials. Try again.','Не удалось создать данные для входа. Повторите попытку.','Giriş maglumatlaryny döredip bolmady. Gaýtadan synanyşyň.'],
  trialHour:['Test · 1 saat','Trial · 1 hour','Тест · 1 час','Synag · 1 sagat'],
  trialTwoHours:['Test · 2 saat','Trial · 2 hours','Тест · 2 часа','Synag · 2 sagat'],
  credentialAuto:['Otomatik kopyalama','Auto-copy','Автокопирование','Awtomatik göçürmek'],
  credentialSeparate:['Türkmence, ardından Rusça','Turkmen, then Russian','Туркменский, затем русский','Türkmençe, soň rusça'],
  credentialHint:['Yapıştırınca Rusça çıkar. İki kopyanın saklanması telefonun pano geçmişine bağlıdır.','Paste inserts Russian. Keeping both copies depends on clipboard history.','При вставке появится русский текст. Хранение обеих копий зависит от истории буфера обмена.','Goýlanda rusça tekst çykar. Iki nusganyň hem saklanmagy buferiň taryhyna bagly.'],
  credentialTogether:['İki dil tek metinde','Both in one message','Оба языка одним текстом','Iki dil bir tekstde'],
  credentialPanel:['Panel dili','Panel language','Язык панели','Paneliň dili'],
  credentialOff:['Yalnız elle','Manual only','Вручную','Diňe el bilen'],
  credentialBoth:['İkisi birlikte','Both','Оба языка','Ikisi bile'],
  credentialTitle:['{user} · Giriş bilgilerini kopyala','{user} · Copy login details','{user} · Скопировать данные для входа','{user} · Giriş maglumatlaryny göçür'],
  credentialDoubleDone:['İkisi de kopyalandı. Son kopya Rusça.','Both copied. Russian is last.','Оба текста скопированы. Последний на русском.','Ikisi hem göçürildi. Soňky nusga rusça.'],
  credentialDone:['Kopyalandı · {choice}','Copied · {choice}','Скопировано · {choice}','Göçürildi · {choice}'],
  credentialManual:['Kopyalamak için dil seç.','Choose a language to copy.','Выберите язык для копирования.','Göçürmek üçin dili saýla.'],
  credentialRetry:['Otomatik kopyalama eksik. Aşağıdan dil seç.','Auto-copy incomplete. Choose a language below.','Автокопирование не завершено. Выберите язык ниже.','Awtomatik göçürmek doly başartmady. Aşakdan dili saýla.'],
  credentialFallback:['Metni seç ve elle kopyala.','Select the text and copy manually.','Выделите текст и скопируйте вручную.','Teksti saýla we el bilen göçür.'],
  customerNote:['Yönetici notu','Admin note','Заметка администратора','Dolandyryjy belligi'],
  noteHelp:['Yalnız yöneticiler görebilir. En fazla 300 karakter. Silmek için boş kaydet.','Only admins can see this. Up to 300 characters. Save an empty note to delete it.','Видно только администраторам. До 300 символов. Очистите поле и сохраните для удаления.','Diňe dolandyryjylar görüp biler. 300 nyşana çenli. Aýyrmak üçin boş sakla.'],
  noteSaved:['Yönetici notu kaydedildi.','Admin note saved.','Заметка сохранена.','Bellik ýatda saklandy.'],
  subscriptionAlertsEdited:['Abonelik uyarıları güncellendi','Subscription alerts updated','Уведомления о подписках обновлены','Abunalyk duýduryşlary täzelendi'],
  sensitivityEdited:['Tünel hassasiyeti güncellendi','Tunnel sensitivity updated','Чувствительность туннеля изменена','Tuneliň duýgurlygy täzelendi'],
  slowdownEdited:['Toplu yavaşlama takibi güncellendi','Group slowdown monitoring updated','Мониторинг массовых замедлений обновлён','Köpçülikleýin haýallama gözegçiligi täzelendi'],
  panelWatchEdited:['Panel kurtarma ayarı güncellendi','Panel recovery setting updated','Параметр восстановления панели обновлён','Paneli dikeltmek sazlamasy täzelendi'],
  noteEdited:['Müşteri notu güncellendi','Customer note updated','Заметка клиента обновлена','Müşderiniň belligi täzelendi'],
  gatewayDisplayEdited:['Tünel görünümü güncellendi','Tunnel display updated','Отображение туннеля обновлено','Tuneliň görnüşi täzelendi'],
  closingWarning:['Kapanmamış oturum · {count}','Sessions still open · {count}','Незакрытые сеансы · {count}','Ýapylmadyk sessiýa · {count}'],
  closingPending:['Hesap işlemi tamamlandı. Oturumların kapandığı henüz doğrulanmadı.','Account updated. Session closure is still unconfirmed.','Действие выполнено. Завершение сеансов ещё не подтверждено.','Hasap işi tamamlandy. Sessiýalaryň ýapylandygy heniz tassyklanmady.'],
  unmatchedCount:['Hesapla eşleşmeyen oturum · {count}','Unmatched sessions · {count}','Сеансы без учётной записи · {count}','Hasaba gabat gelmeýän sessiýa · {count}'],
  reviewAccess:['Oturumu açık, erişimi kapalı','Access closed, sessions open','Есть сеансы без доступа','Giriş ýapyk, sessiýa açyk'],
  sampleOld:['Ölçüm eski','Stale data','Нет свежих данных','Köne ölçeg'],
  newPasswordPlaceholder:['15–256 karakter','15–256 characters','15–256 символов','15–256 nyşan'],
  admin_password_current:['Mevcut panel şifresi hatalı.','Incorrect current panel password.','Текущий пароль панели неверен.','Paneliň häzirki paroly nädogry.'],
  admin_password_busy:['Şifre kaydedilemedi. Tekrar dene.','Could not save your password. Try again.','Не удалось сохранить пароль. Повторите попытку.','Parol ýatda saklanmady. Gaýtadan synanyşyň.'],
  admin_password_policy:[
    'Farklı bir şifre seç. 15–256 karakter kullan. Kontrol karakteri veya tek karakterin tekrarını kullanma.',
    'Choose a different password of 15–256 characters. Avoid control characters and a single repeated character.',
    'Выберите другой пароль длиной 15–256 символов. Не используйте управляющие символы или повтор одного знака.',
    '15–256 nyşandan ybarat başga parol saýlaň. Dolandyryş nyşanlaryny ýa-da bir nyşanyň gaýtalanmagyny ulanmaň.'
  ],
  adminPasswordChanged:['Panel şifresi güncellendi','Panel password updated','Пароль панели изменён','Paneliň paroly täzelendi'],
  adminSignInAgain:['Şifre değişti. Yeniden giriş yap.','Password changed. Sign in again.','Пароль изменён. Войдите снова.','Parol üýtgedildi. Gaýtadan giriň.'],
  activityQuery:['Hareketlerde ara','Search activity','Поиск по истории','Hereketleri gözle'],
  activityType:['İşlem türü','Action type','Тип действия','Işlem görnüşi'],
  activityAll:['Tüm işlemler','All actions','Все действия','Ähli işler'],
  activityMissing:['Gösterilen kayıtlarda eşleşme yok.','No matches in the loaded events.','Нет совпадений среди загруженных событий.','Ýüklenen ýazgylarda gabat gelýän ýok.'],
};
for (const [index, code] of ['tr','en','ru','tk'].entries()) {
  for (const [key, translations] of Object.entries(accountWords)) words[code][key] = translations[index];
}

const eventLabels = {
  'Seçili cihaz için sertifika yenileme izni açıldı':'deviceReplaceOpened13',
  'Seçili cihazın sertifikası yenilendi':'deviceReplaced13',
  'Parolasız giriş için anında etkinleştirme istendi':'deviceRequested100',
  'Sunucular boşken parolasız girişin açılması planlandı':'deviceScheduled99',
  'Parolasız giriş için bekleyen etkinleştirmeler durduruldu':'deviceUnscheduled99',
  'Müşteri geri yüklendi':'accountRestoredG1',
  'Müşteri kaydı kalıcı olarak silindi':'accountPurgedG1',
  'Toplu müşteri işlemi':'accountBatchG1',
  'Panel şifresi güncellendi':'adminPasswordChanged',
  'Cihaz sınırı uyarıları güncellendi':'monitorDevicesEdited',
  'Abonelik uyarıları güncellendi':'subscriptionAlertsEdited',
  'Tünel hassasiyeti güncellendi':'sensitivityEdited',
  'Toplu yavaşlama takibi güncellendi':'slowdownEdited',
  'Panel kurtarma ayarı güncellendi':'panelWatchEdited',
  'Müşteri notu güncellendi':'noteEdited', 'Tünel görünümü güncellendi':'gatewayDisplayEdited',
  'Tünel giriş ayarları güncellendi':'gatewaySettingsEvent',
  'Tünel müşteri listesi güncellendi':'tunnelListSaved', 'Müşterinin VPN tüneli değiştirildi':'tunnelMoved',
  'Müşterilerin sunucu erişimi kaydedildi':'moveAccessEvent87', 'Bekleyen müşteri taşıması iptal edildi':'moveCancelled87',
  'Müşteri node izinleri güncellendi':'nodeAccessSaved', 'Node ayarları güncellendi':'nodeSettingsEvent',
  'Otomatik yedeğe geçiş ayarı güncellendi':'nodeFailoverEvent', 'Node kurulum işlemi':'nodeSetupEvent',
  'Müşteri tünel izinleri güncellendi':'tunnelListSaved',
  'Müşteri oluşturuldu':'eventAdd','Müşteri silindi':'eventDelete','Müşteri durduruldu':'eventDisable',
  'Müşteri etkinleştirildi':'eventEnable','Abonelik süresi güncellendi':'eventExpiry',
  'VPN parolası yenilendi':'eventPassword','DNS ayarları değiştirildi':'eventDns',
  'VPN DNS ayarları düzeltildi':'eventDns','Varsayılan VPN DNS adresleri uygulandı':'eventDns',
  'VPN servisi yeniden başlatıldı':'eventRestart','Abonelik ve VPN uçları güncellendi':'eventNetwork'
};

function compactHistory(items, expanded = false) {
  const first = items.slice(0, 3).join('');
  if (items.length <= 3) return first;
  const more = escapeHtml(fill('showMoreHistory', { count:items.length - 3 }));
  const less = escapeHtml(t('showLessHistory'));
  return first + `<details class="history-more" ${expanded ? 'open' : ''}><summary><span class="history-more-label">${more}</span><span class="history-less-label">${less}</span><i class="history-chevron" aria-hidden="true"></i></summary><div class="history-extra">${items.slice(3).join('')}</div></details>`;
}

const activityLabel = action => Object.hasOwn(eventLabels,action) ? t(eventLabels[action]) : action;
function renderActivityTypes(events) {
  const select = $('#activity-type');
  const current = select.value;
  select.replaceChildren(new Option(t('activityAll'), ''), ...[...new Set(events.map(event => event.action))]
    .sort((a,b) => customerFormats().names(activityLabel(a), activityLabel(b)))
    .map(action => new Option(activityLabel(action),action)));
  if ([...select.options].some(option => option.value === current)) select.value = current;
}

function renderEvents(events = []) {
  const box = $('#activity-list');
  const expanded = Boolean(box.querySelector('.history-more[open]'));
  if (!events.length) { box.innerHTML = `<p class="muted">${escapeHtml(t('noActivity'))}</p>`; return; }
  const query = $('#activity-search').value.trim().toLowerCase();
  const action = $('#activity-type').value;
  const filtered = events.filter(event => (!action || event.action === action) &&
    (!query || [activityLabel(event.action),event.detail,dateText(event.created_at,{dateStyle:'medium',timeStyle:'short'})]
      .some(value => value?.toLowerCase().includes(query))));
  if (!filtered.length) { box.textContent = t('activityMissing'); return; }
  box.innerHTML = compactHistory(filtered.map((event) => {
    const label = activityLabel(event.action);
    return `<article class="activity-item"><span class="activity-mark"></span><div><b>${escapeHtml(label)}</b><p>${escapeHtml(event.detail || t('done'))}</p></div><time>${escapeHtml(dateText(event.created_at, { dateStyle:'medium', timeStyle:'short' }))}</time></article>`;
  }), expanded);
}

$('#activity-search').oninput = $('#activity-type').onchange = () => renderEvents(cachedState?.events);

let telemetry = null;
let rateSources = new Map();
let trafficMeasurement = null;
let serverOffset = 0;
let telemetryAt = 0;
let staleTimer, expiryTimer;
let expiryDueOnReturn = false;
const staleAfter = () => Math.max(30,customerRefreshSeconds + 10) * 1000;
const sampleFresh = at => Boolean(at && Date.now() >= at && Date.now() - at < staleAfter());
const liveTelemetry = () => telemetry?.available && sampleFresh(telemetryAt);

// Manual mode still has two deadlines. Expire live indicators without
// pretending an old sample is current, then recheck on an account boundary.
function armStaleTimer() {
  clearTimeout(staleTimer);
  const next = [telemetryAt,presenceView?.at].filter(sampleFresh);
  if (!next.length) return;
  staleTimer = setTimeout(() => {
    refreshCustomerRows();
    if (presenceView) renderPresence();
    if (clientHistoryUser && $('#client-history-dialog').open) renderClientHistory(clientHistoryUser);
    armStaleTimer();
  },Math.max(1,Math.min(...next) + staleAfter() - Date.now()));
}

// The dashboard and expiry timer see the same immutable account snapshot.
// Keep counts only until an expiry, a day change or a backwards clock correction.
const customerSummaries = new WeakMap();
function customerSummary(users, now) {
  const tomorrow = new Date(now*1000).setHours(24,0,0,0);
  const previous = customerSummaries.get(users);
  if (previous && previous.length === users.length && previous.tomorrow === tomorrow &&
      previous.last <= now && now < previous.next) return previous;
  let today = 0, expired = 0, active = 0, keys = 0, last = 0, next = Infinity;
  for (const user of users) {
    const status = customerAccountStatus(user, now);
    if (status === 'active') {
      active++;
      if (user.expires_at > now) {
        next = Math.min(next, user.expires_at);
        if (user.expires_at * 1000 < tomorrow) today++;
      }
    } else if (status === 'expired') {
      expired++;
      if ((user.status || 'active') === 'active') last = Math.max(last, user.expires_at);
    }
    if (user.profile_token || user.profile_url) keys++;
  }
  const summary = {today,expired,active,keys,last,next,tomorrow,length:users.length,connected:new Map()};
  if (users.length >= 1000) customerSummaries.set(users,summary);
  return summary;
}

function armExpiryTimer() {
  clearTimeout(expiryTimer);
  const now = Date.now()/1000 + serverOffset;
  const {next} = customerSummary(cachedState?.users || [], now);
  if (!Number.isFinite(next)) return;
  const wait = Math.ceil((next - now) * 1000);
  // Browsers cannot represent timeouts beyond about 24 days.
  expiryTimer = setTimeout(wait > 2147483647 ? armExpiryTimer : onCustomerExpiry, Math.min(2147483647,wait));
}

function onCustomerExpiry() {
  armExpiryTimer();
  expiryDueOnReturn = true;
  if (document.hidden) return;
  if (presenceView) {
    renderPresence();
    void refreshPresence();
    return;
  }
  if (!['customers','overview'].includes(document.body.dataset.view)) return;
  expiryDueOnReturn = false;
  refreshCustomerRows();
  // Fetch the account snapshot first. It checks expiry on the server.
  void syncCustomers({force:true}).then(() => refreshTelemetry());
}

function customerAccountStatus(user, now = Date.now() / 1000 + serverOffset) {
  const status = user.status || 'active';
  return status === 'active' && user.expires_at != null && Number(user.expires_at) > 0 && Number(user.expires_at) <= now
    ? 'expired' : status;
}

// Reuse locale data for every row in the same language. Avoid keeping any
// account or session data in a formatter cache.
let cachedFormats;
function customerFormats() {
  if (cachedFormats?.language !== language) {
    cachedFormats = {
      language,
      integer:new Intl.NumberFormat(locale(), { maximumFractionDigits:0 }),
      decimal:new Intl.NumberFormat(locale(), { maximumFractionDigits:2 }),
      percent:new Intl.NumberFormat(locale(), { style:'percent', maximumFractionDigits:1 }),
      timestamp:new Intl.DateTimeFormat(locale(), { dateStyle:'medium', timeStyle:'short' }),
      dates:new Map(),
      health:new Intl.NumberFormat(locale(), { maximumFractionDigits:1 }),
      names:new Intl.Collator(locale()).compare,
    };
  }
  return cachedFormats;
}

function remainingTime(user) {
  if (!user.expires_at) return t('unlimitedDate');
  const seconds = Math.max(0, user.expires_at - (Date.now() / 1000 + serverOffset));
  if (!seconds) return t('expired');
  const formatter = customerFormats().integer;
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor(seconds / 3600) % 24;
  if (days) return fill('daysHours', { days:formatter.format(days), hours:formatter.format(hours) });
  if (hours) return fill('hoursMinutes', { hours:formatter.format(hours), minutes:formatter.format(Math.max(0, Math.floor(seconds / 60) % 60)) });
  return fill('minutesOnly', { minutes:formatter.format(Math.max(1, Math.ceil(seconds / 60))) });
}

function trafficText(value) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
  let amount = Number(value) || 0;
  let unit = 0;
  while (amount >= 1000 && unit < units.length - 1) { amount /= 1000; unit++; }
  return `${(unit ? customerFormats().decimal : customerFormats().integer).format(amount)} ${units[unit]}`;
}

function speedText(rate, formatter) {
  if (rate >= 1000) return `${formatter.format(rate / 1000)} Gbps`;
  if (rate >= 1 || rate === 0) return `${formatter.format(rate)} Mbps`;
  if (rate >= .001) return `${formatter.format(rate * 1000)} Kbps`;
  return `${formatter.format(rate * 1e6)} bps`;
}

function trafficRatesBetween(previous, current) {
  const users = new Map();
  if (!current.available) return { users, total:null, status:'telemetryUnavailable' };

  const seconds = current.server_time - previous?.server_time;
  const canCompare = previous?.available && seconds >= 1 && seconds <= 65;
  const beforeUsers = canCompare ? previous.users || {} : {};
  const mbps = canCompare ? 8 / seconds / 1e6 : 0;
  let activeSessions = 0;
  let measuredSessions = 0;
  let totalUpload = 0;
  let totalDownload = 0;
  let missingCounters = false;

  for (const [user, item] of Object.entries(current.users || {})) {
    if (!item.sessions) continue;
    activeSessions += item.sessions;
    const counters = Object.entries(item.live_counters || {});
    missingCounters ||= counters.length !== item.sessions;
    if (!Object.hasOwn(beforeUsers, user)) continue;
    const before = beforeUsers[user];
    let measured = 0;
    let upload = 0;
    let download = 0;
    // A newly connected session or reset counter needs a second sample.
    for (const [id, [up, down]] of counters) {
      const [oldUp, oldDown] = before.live_counters?.[id] || [];
      if (![up, down, oldUp, oldDown].every(Number.isSafeInteger) || up < oldUp || down < oldDown) continue;
      upload += up - oldUp;
      download += down - oldDown;
      measured++;
    }
    measuredSessions += measured;
    totalUpload += upload;
    totalDownload += download;
    if (measured === item.sessions && item.sessions === before.sessions) {
      users.set(user, { upload:upload * mbps, download:download * mbps, seconds });
    }
  }
  if (!measuredSessions && activeSessions) {
    return { users, total:null, status:missingCounters ? 'speedUnavailable' : 'speedSampling' };
  }
  return { users, total:{
    upload:totalUpload * mbps, download:totalDownload * mbps,
    partial:measuredSessions < activeSessions, seconds:measuredSessions ? seconds : 0,
  } };
}

function telemetryFor(user) {
  const profiles = telemetry?.users;
  return profiles && Object.hasOwn(profiles, user.username) ? profiles[user.username] : null;
}

function connectionFor(user) {
  const account = customerAccountStatus(user);
  if (account !== 'active') return account;
  if (!telemetry?.available) return 'unknown';
  if (!sampleFresh(telemetryAt)) return 'sampleOld';
  return telemetryFor(user)?.sessions ? 'online' : telemetry.coverage_complete === false ? 'unknown' : 'offline';
}

function fleetTrafficRates(report) {
  const next = new Map();
  const users = new Map();
  const total = { upload:0, download:0, seconds:0, partial:report.coverage_complete === false };
  let hasSessions = false;
  let status = report.available ? 'speedSampling' : 'telemetryUnavailable';
  for (const [id, source] of Object.entries(report.sources || { local:report })) {
    const previous = rateSources.get(id);
    const rates = previous?.source.server_time === source.server_time
      ? previous.rates : trafficRatesBetween(previous?.source, source);
    next.set(id, { source, rates });
    hasSessions ||= Object.values(source.users || {}).some(user => user.sessions);
    if (rates.total) {
      total.upload += rates.total.upload;
      total.download += rates.total.download;
      total.seconds = Math.max(total.seconds, rates.total.seconds);
      total.partial ||= rates.total.partial;
    } else {
      total.partial = true;
      if (rates.status === 'speedUnavailable') status = rates.status;
    }
    for (const [name, rate] of rates.users) {
      const current = users.get(name) || { upload:0, download:0, seconds:0, sessions:0 };
      current.upload += rate.upload;
      current.download += rate.download;
      current.seconds = Math.max(current.seconds, rate.seconds);
      current.sessions += source.users[name].sessions;
      users.set(name, current);
    }
  }
  rateSources = next;
  for (const [name, rate] of users) {
    if (rate.sessions !== report.users?.[name]?.sessions) users.delete(name);
  }
  const measured = total.seconds > 0 || (!hasSessions && report.available && !total.partial);
  return { users, total:measured ? total : null, status };
}

function openCustomersByFilter(filter) {
  $('#customer-search').value = '';
  $('#customer-filter').value = filter;
  if (!$('#customer-filter').value) $('#customer-filter').value = 'all';
  $('#tunnel-filter').value = '';
  customerPage = 1;
  customerListDirty = true;
  showView('customers');
  $('#customers').scrollIntoView({block:'start'});
}

// Only opaque identifiers issued by the server may be saved. A favorite of an
// older account cannot be inherited by a new account with the same username.
const pinStore = 'oc-customer-stars-v1';
const validPin = key => typeof key === 'string' && /^[a-f0-9]{64}$/.test(key);
function readCustomerStars() {
  try {
    const ids = JSON.parse(localStorage.getItem(pinStore) || '[]');
    return new Set(ids.filter(validPin));
  } catch { return new Set(); }
}
let customerStars = readCustomerStars();
const transientStars = new Set();
function customerStarred(user) {
  return validPin(user.favorite_id) ? customerStars.has(user.favorite_id) : transientStars.has(user.profile_token);
}
function toggleCustomerStar(user) {
  sortedCustomers81.delete(cachedState.users);
  const saved = validPin(user.favorite_id);
  const key = saved ? user.favorite_id : user.profile_token;
  const pins = saved ? customerStars : transientStars;
  if (pins.has(key)) pins.delete(key);
  else pins.add(key);
  if (saved) {
    try { localStorage.setItem(pinStore, JSON.stringify([...pins])); }
    catch { toast(t('customerStarTemporary')); }
  } else toast(t('customerStarTemporary'));
  const users = cachedState.users;
  const visible = visibleCustomers(users);
  const index = visible.indexOf(user);
  if (index >= 0) customerPage = Math.floor(index / customerPageSize) + 1;
  renderUsers(users);
  const active = $('#users-body details[open] [data-action="favorite"]');
  if (active) {
    active.focus({preventScroll:true});
    active.closest('details').querySelector('summary').scrollIntoView({block:'center'});
  }
}
window.addEventListener('storage', event => {
  if (event.key !== pinStore && event.key !== null) return;
  customerStars = readCustomerStars();
  if (cachedState) sortedCustomers81.delete(cachedState.users);
  if (cachedState) renderUsers(cachedState.users);
});

function offlineForWeek(user, now) {
  const usage = telemetryFor(user);
  if (connectionFor(user) !== 'offline' || !telemetry.recording || usage?.partial || usage?.sessions !== 0) return false;
  const left = usage.disconnected_at;
  return Number.isFinite(left) && left > 0 && left >= (user.created_at || 0)
    && left >= (usage.connected_at || 0) && left <= now - 7 * 86400;
}

function customerTraffic(user) {
  const usage = telemetryFor(user);
  return usage ? (usage.download || 0) + (usage.upload || 0) : -1;
}

let customerTrafficFirst = false;
function matchingCustomers(users, search, filter, tunnel, now = new Date(Date.now() + serverOffset * 1000)) {
  const query = search.trim().toLowerCase();
  const days = {expiry1:1, expiry3:3, expiry7:7}[filter];
  const end = new Date(now);
  end.setHours(0, 0, 0, 0);
  end.setDate(end.getDate() + (days || 0));
  return users.filter(user => {
    if (query && !user.username.toLowerCase().includes(query) && !(user.note || '').toLowerCase().includes(query)
        && !(user.group || '').toLowerCase().includes(query) && !(user.dealer || '').toLowerCase().includes(query)) return false;
    if (!matchesTunnel(user, tunnel)) return false;
    if (filter === 'favorites') return customerStarred(user);
    if (filter === 'single') return singleServer97(user);
    if (filter === 'moving') return Boolean(user.pending_move);
    if (filter === 'inactive7') return offlineForWeek(user, now.getTime() / 1000);
    if (days) return customerAccountStatus(user) === 'active' && user.expires_at * 1000 > now.getTime() && user.expires_at * 1000 < end.getTime();
    if (filter === 'closing') return customerAccountStatus(user) !== 'active' && liveTelemetry() && telemetryFor(user)?.sessions > 0;
    return filter === 'all' || connectionFor(user) === filter;
  });
}
// Each sync replaces the snapshot. Only reuse static ordering, never activity or expiry filters.
const sortedCustomers81 = new WeakMap();
function visibleCustomers(users, now) {
  const filter = $('#customer-filter').value;
  const days = filter.startsWith('expiry');
  const compareNames = customerFormats().names;
  const query = $('#customer-search').value, tunnel = $('#tunnel-filter').value;
  const reuse = users.length >= 1000 && filter === 'all' && !customerTrafficFirst && !tunnel;
  let cache = reuse && sortedCustomers81.get(users);
  if (cache && cache.language === language && cache.length === users.length) {
    if (cache.query !== query) {
      cache.rows = query.trim() ? matchingCustomers(cache.sorted,query,filter,'',now) : cache.sorted;
      cache.query = query;
    }
    return cache.rows;
  }
  const sorted = (reuse ? users.slice() : matchingCustomers(users, query, filter, tunnel, now)).sort((a, b) => {
    if (customerTrafficFirst) {
      const traffic = customerTraffic(b) - customerTraffic(a);
      if (traffic) return traffic;
    }
    const pinned = (customerStars.size || transientStars.size) && Number(customerStarred(b)) - Number(customerStarred(a));
    return pinned || (days ? a.expires_at - b.expires_at : (Number(b.created_at) || 0) - (Number(a.created_at) || 0))
      || compareNames(a.username, b.username);
  });
  if (!reuse) return sorted;
  const rows = query.trim() ? matchingCustomers(sorted,query,filter,'',now) : sorted;
  sortedCustomers81.set(users, {length:users.length,language,query,sorted,rows});
  return rows;
}

function paginateCustomers(items, requestedPage, size) {
  const pages = Math.max(1, Math.ceil(items.length / size));
  const page = Math.max(1, Math.min(pages, requestedPage));
  const start = (page - 1) * size;
  return { page, pages, total:items.length, start:items.length ? start+1 : 0,
    end:Math.min(start+size,items.length), rows:items.slice(start,start+size) };
}
function customerPageNumbers(page, pages) {
  if (pages <= 5) return Array.from({length:pages},(_,i)=>i+1);
  if (page <= 3) return [1,2,3,4,'…',pages];
  if (page >= pages-2) return [1,'…',pages-3,pages-2,pages-1,pages];
  return [1,'…',page-1,page,page+1,'…',pages];
}
function currentCustomerPage(users, keepOpen = false) {
  const visible = visibleCustomers(users);
  const open = keepOpen && customerRows.get($('#users-body details[open]'));
  if (open?.profile_token) {
    const index = visible.findIndex(user => user.username === open.username && user.profile_token === open.profile_token);
    if (index >= 0) customerPage = Math.floor(index / customerPageSize) + 1;
  }
  const result = paginateCustomers(visible,customerPage,customerPageSize);
  customerPage = result.page;
  return result;
}
function renderCustomerPager(info) {
  const pager = $('#customer-pager');
  const previous = $('#customer-page-prev'), next = $('#customer-page-next');
  previous.disabled = info.page <= 1;
  next.disabled = info.page >= info.pages;
  const numbers = $('#customer-page-numbers');
  const markup = customerPageNumbers(info.page,info.pages).map(value => value === '…'
    ? '<span class="customer-page-gap" aria-hidden="true">…</span>'
    : `<button type="button" class="button ghost customer-page-number" data-page="${value}" aria-label="${escapeHtml(fill('customerPageLabel',{page:value}))}" ${value===info.page?'aria-current="page"':''}>${value}</button>`).join('');
  if (numbers.dataset.rendered !== markup) { numbers.innerHTML=markup; numbers.dataset.rendered=markup; }
  $('#customer-page-size').value=String(customerPageSize);
  $('#customer-page-range').textContent=fill('customerPageRange',{start:info.start,end:info.end,total:info.total});
  pager.hidden = !cachedState;
}
// Associate a visible summary with its account without exposing profile
// tokens in the DOM. Only mount the detailed controls when needed.
const customerRows = new WeakMap();
const customerRowViews = new WeakMap();
const compactCustomers = window.matchMedia('(max-width: 650px)');
let customerListDirty = false;
function rememberCustomerPosition() {
  if (!window.scrollY || document.body.dataset.view !== 'customers') return;
  const boundary = $('#customer-sticky').getBoundingClientRect().bottom;
  const visible = row => {
    const box = row.getBoundingClientRect();
    return box.bottom > boundary && box.top < window.innerHeight;
  };
  const open = $('#users-body details[open]');
  const anchor = open && visible(open) ? open : [...$('#users-body').children].find(visible);
  if (!anchor) return;
  const top = anchor.getBoundingClientRect().top;
  return () => {
    if (!anchor.isConnected) return;
    const shift = anchor.getBoundingClientRect().top - top;
    if (shift) window.scrollBy({top:shift,behavior:'instant'});
  };
}
function pendingDestination(move) {
  if (move.general) return t('generalRouteHeading');
  const nodes = move.node_all ? [t('nodeAll')] :
    (move.node_names || []).map(name => name === 'local' ? t('tunnelLocal') : name);
  const tunnels = move.tunnel_all ? [t('accessAll')] : move.tunnel_names || [];
  return [...nodes, ...tunnels].join(' · ') || move.target;
}

function pendingMoveLabel(move) {
  return t('movePending87') + ' → ' + pendingDestination(move);
}

function pendingMoveReason(move, compact = false) {
  const reason = move.reason || move.status;
  const message = {online:compact ? 'moveOnlineWait' : 'moveQueue87', waiting:'moveCheck87',
    confirming:'moveCheck87', checking_offline:'moveCheckOffline', inventory:'moveInventoryWait',
    target:'moveTargetWait', changed:'moveChanged87'}[reason];
  return t(message || (compact ? 'moveUnavailable86' : 'moveUnavailable87'));
}

function pendingMoveInfo(user) {
  const move = user.pending_move;
  if (!move) return '';
  return `<section class="pending-move-info">
    <strong>${escapeHtml(pendingMoveLabel(move))}</strong>
    <small>${escapeHtml(pendingMoveReason(move))}</small>
    <button class="button ghost" type="button" data-action="cancel-move" data-user="${escapeHtml(user.username)}">${escapeHtml(t('moveCancel87'))}</button>
  </section>`;
}

function renderUsers(users = [], info = null, keepPosition = false) {
  const restore = keepPosition ? rememberCustomerPosition() : null;
  $('#user-count').textContent = users.length;
  if (document.body.dataset.view !== 'customers') {
    customerListDirty = true;
    if (document.body.dataset.view === 'overview') paintDashboard(users, customerFormats().decimal);
    return;
  }
  customerListDirty = false;
  const list = $('#users-body');
  info ||= currentCustomerPage(users, keepPosition);
  const visible = info.rows;
  renderCustomerPager(info);
  $('#customer-inactive-hint').hidden = $('#customer-filter').value !== 'inactive7';
  const sort = $('#customer-traffic-sort');
  sort.setAttribute('aria-pressed',String(customerTrafficFirst));
  sort.setAttribute('aria-label',t('customerTrafficSort'));
  sort.title = t('customerTrafficSort');
  const previous = new Map(Array.from(list.querySelectorAll('.customer-detail'), row => [row.dataset.user,row]));
  if (!visible.length) {
    list.innerHTML = `<p class="customer-empty muted">${escapeHtml(t(users.length ? 'noMatchingCustomers' : 'noCustomers'))}</p>`;
  } else {
    const renew = $('#customer-filter').value.startsWith('expiry');
    const hasTunnels = accessGates().length > 0;
    const rows = visible.map(user => {
      const name = escapeHtml(user.username);
      const status = customerAccountStatus(user);
      const assigned = [user.tunnel_all || assignedIds(user).length ? accessLabel(user) : '', selectedNodeLabels(user)].filter(Boolean).join(' · ');
      const pinned = customerStarred(user);
      let row = previous.get(user.username);
      const old = customerRowViews.get(row);
      // Only fingerprint the visible page. The profile reference stays out of the DOM.
      const signature = JSON.stringify([user, status, assigned, language, renew, hasTunnels, pinned]);
      if (!old || !user.profile_token || old.profile !== user.profile_token) {
        row = document.createElement('details');
        row.className = 'customer-detail';
        row.setAttribute('name', 'customer-profile');
        row.dataset.user = user.username;
      }
      customerRows.set(row,user);
      if (customerRowViews.get(row)?.signature === signature) return row;
      const history = row.open && old?.language === language && row.querySelector('.disconnect-history:not([hidden])');
      customerRowViews.set(row,{signature, language, profile:user.profile_token});
      row.dataset.accountStatus = status;
      row.toggleAttribute('data-starred',pinned);
      row.innerHTML = `
          <summary class="customer-summary">
            <span class="customer-identity"><i class="customer-dot" aria-hidden="true"></i><span><strong title="${name}">${name}</strong><small class="customer-device"></small>
              ${assigned ? `<small class="assigned-caption" title="${escapeHtml(assigned)}">${escapeHtml(assigned)}</small>` : ''}</span></span>
            <span class="customer-status"><span class="connection-state${status === 'disabled' ? ' customer-paused' : ''}"></span><small class="customer-term"></small></span>
            <span class="traffic-summary"><strong class="traffic-number">—</strong><small class="traffic-rate" hidden></small></span>
            <i class="customer-chevron" aria-hidden="true"></i>
            ${user.pending_move ? `<small class="pending-move-summary" title="${escapeHtml(pendingDestination(user.pending_move))}">${escapeHtml(pendingMoveLabel(user.pending_move))}</small>` : ''}
          </summary>`;
      if (history) {
        row.insertAdjacentHTML('beforeend',customerDetails(user, true));
        row.querySelector('.disconnect-history').replaceWith(history);
        row.querySelector('.disconnect-toggle').setAttribute('aria-expanded','true');
      }
      return row;
    });
    const keep = new Set(rows);
    for (const row of [...list.children]) if (!keep.has(row)) row.remove();
    rows.forEach((row, index) => {
      if (list.children[index] !== row) list.insertBefore(row,list.children[index] || null);
    });
  }
  paintCustomers(users);
  restore?.();
}

function customerInformation(user) {
  const name = escapeHtml(user.username);
  const label = key => escapeHtml(t(key));
  const status = customerAccountStatus(user);
  const expiry = Number(user.expires_at) || '';
  const pinned = customerStarred(user);
  return `<div class="customer-information">
            ${compactCustomers.matches ? `<div class="customer-information-title"><strong>${label('customerInfo')}</strong><button type="button" data-action="close-info" aria-label="${label('closeModal')}">×</button></div>` : ''}
            ${pendingMoveInfo(user)}
            <dl class="customer-facts">
              <div><dt>${label('remaining')}</dt><dd><strong class="time-left"></strong>${expiry ? `<small>${escapeHtml(dateText(expiry))}</small><progress class="expiry-meter" aria-label="${label('remaining')}" max="100"></progress>` : ''}</dd></div>
              <div><dt>${label('traffic')}</dt><dd class="traffic-detail">—</dd></div>
              <div class="customer-speed" hidden><dt>${label('liveSpeed')}</dt><dd><span class="speed-download"></span><span class="speed-upload" hidden></span><small class="speed-window" hidden></small></dd></div>
              <div><dt>${label('accountState')}</dt><dd>${label(status)} · <span class="device-count"></span><small class="session-transport" hidden></small></dd></div>
              <div><dt>${label('lastDisconnect')}</dt><dd><time class="last-disconnect"></time></dd></div>
              <div><dt>${label('lastConnect')}</dt><dd><time class="last-connect"></time></dd></div>
              ${selectedNodeLabels(user) ? `<div class="tunnel-permissions"><dt>${label('nodeAccess')}</dt><dd>${escapeHtml(selectedNodeLabels(user))}</dd></div>` : ''}
              ${user.tunnel || user.tunnel_all || user.tunnels?.length ? `<div class="tunnel-permissions"><dt>${label('customerTunnel')}</dt><dd>${escapeHtml(accessLabel(user))}</dd></div>` : ''}
            </dl>
            <div class="customer-private">
              <button type="button" class="customer-note" data-action="note" data-user="${name}" aria-haspopup="dialog">
                <span>${label('customerNote')}</span><span aria-hidden="true">✎</span>
                ${user.note ? `<span class="note-preview">${escapeHtml(user.note)}</span>` : ''}
              </button>
              <button type="button" class="customer-star" data-action="favorite" data-user="${name}" aria-pressed="${pinned}"
                aria-label="${label(pinned ? 'customerUnstar' : 'customerStar')}" title="${label(pinned ? 'customerUnstar' : 'customerStar')}">${pinned ? '★' : '☆'}</button>
            </div>
            <button type="button" class="disconnect-toggle" data-action="disconnects" data-user="${name}" aria-expanded="false">${label('recentDisconnects')}<i class="history-chevron" aria-hidden="true"></i></button>
            <div class="disconnect-history" aria-live="polite" hidden></div>
            ${status === 'active' && user.setup_url && user.setup_password_saved === false ? `<p class="customer-setup-note muted">${label('setupPasswordMissing')}</p>` : ''}
            ${user.password_missing ? `<p class="customer-setup-note muted">${label('missingPasswordHint')}</p>` : ''}
          </div>`;
}

function customerDetails(user, inspecting = false) {
  const name = escapeHtml(user.username);
  const label = key => escapeHtml(t(key));
  const compact = compactCustomers.matches;
  const status = customerAccountStatus(user);
  const expiry = Number(user.expires_at) || '';
  const renew = expiry && $('#customer-filter').value.startsWith('expiry');
  const canShare = status === 'active' && user.setup_url;
  const profile = canShare ? `data-url="${escapeHtml(user.setup_url)}"` : 'disabled';
  const short = {'copy-setup':label('customerLinkShort'), clients:label('customerClientsShort'), qr:'QR', expiry:label('term')};
  const actionButton = (action, key, attrs = '', menu = false) => {
    const kind = menu ? 'menu-item' : 'icon';
    const icon = action === 'renew-month' ? 'expiry' : action;
    return `<button class="button ghost customer-action-${kind} ${action === 'delete' ? 'danger' : ''}" type="button" data-action="${action}" data-user="${name}" title="${label(key)}" aria-label="${label(key)}" ${attrs}>${customerActionIcon(icon)}<span>${menu ? label(key) : short[action]}</span></button>`;
  };
  return `<div class="customer-expanded">
            ${compact ? '' : customerInformation(user)}
            <div class="customer-actions">
              ${compact || canShare ? actionButton('copy-setup', 'personalSetup', profile) : ''}
              ${compact || canShare ? actionButton('qr', 'profileQr', profile) : ''}
              ${actionButton('clients', 'clientHistory')}
              ${actionButton('expiry', 'term', `data-expires="${expiry}"`)}
              ${renew && !compact ? `<button type="button" class="button ghost" data-action="renew-month" data-user="${name}" data-expires="${expiry}">${label('renewMonth')}</button>` : ''}
              <div class="customer-more-wrap">
                <button class="button ghost customer-action-icon" type="button" data-menu-toggle="${name}" aria-label="${label('moreActions')}" title="${label('moreActions')}" aria-expanded="false" aria-haspopup="true">${customerActionIcon('more')}<span>${label('customerMoreShort')}</span></button>
                <div class="customer-more-menu" data-menu-for="${name}" role="group" aria-label="${label('moreActions')}" hidden>
                  ${compact ? actionButton('inspect', 'customerInfo', `aria-expanded="${inspecting}"`, true) : ''}
                  ${compact && renew ? actionButton('renew-month', 'renewMonth', `data-expires="${expiry}"`, true) : ''}
                  ${actionButton('limit', 'deviceLimitAction', `data-limit="${Number(user.max_same_clients) || 1}"`, true)}
                  ${user.pending_move ? actionButton('cancel-move', 'moveCancel87', 'aria-haspopup="dialog"', true)
                    : cachedState?.tunnel_policy?.hook_ready ? actionButton('server-move', 'moveCustomer87', 'aria-haspopup="dialog"', true) : ''}
                  <button type="button" class="button ghost customer-action-menu-item customer-access-toggle"
                    data-action="server-access" data-user="${name}" aria-expanded="false">
                    ${customerActionIcon('nodes')}<span>${label('accessTitle90')}</span><small aria-live="polite">${escapeHtml(selectedAccess90(user))}</small>
                  </button>
                  ${user.username === 'Userrtm' ? '' : actionButton('device-login','deviceTitle98','aria-haspopup="dialog"',true)}
                  ${actionButton('password', 'password', '', true)}
                  <button type="button" class="button ghost customer-account-switch" role="switch" ${user.password_missing && status === 'disabled' ? 'disabled' : ''} aria-checked="${status === 'active'}" aria-label="${label('accountSwitch')}" data-action="account-switch" data-user="${name}" data-status="${escapeHtml(status)}" data-expires="${expiry}"><span class="account-switch-copy"><strong>${label('accountSwitch')}</strong><small>${label(status === 'disabled' ? 'accountPaused' : status)}</small></span><i class="account-switch-track" aria-hidden="true"></i></button>
                  ${actionButton('delete', 'delete', '', true)}
                </div>
              </div>
            </div>
            ${compact && inspecting ? customerInformation(user) : ''}
          </div>`;
}

function closeCustomerInformation(row) {
  row.removeAttribute('data-inspecting');
  row.querySelector('[data-action="inspect"]')?.setAttribute('aria-expanded','false');
  closeDisconnects(row);
  if (compactCustomers.matches) row.querySelector('.customer-information')?.remove();
}

// Keep action order, focus order and available controls in sync on rotation.
compactCustomers.addEventListener('change', () => {
  for (const section of $('#users-body').querySelectorAll('.customer-expanded')) {
    const row = section.closest('.customer-detail');
    row.removeAttribute('data-inspecting');
    section.remove();
    if (row.open) paintCustomerRow(row, customerRows.get(row), customerFormats().decimal);
  }
});

// Keep the tapped summary in place as the previous row collapses. Explicitly
// close it for browsers that do not yet support exclusive named details.
$('#users-body').addEventListener('click', event => {
  const row = event.target.closest('.customer-summary')?.parentElement;
  const user = customerRows.get(row);
  if (!user || row.open || event.defaultPrevented) return;
  const previous = $('#users-body .customer-detail[open]');
  const shift = previous && previous.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING;
  const top = shift && row.getBoundingClientRect().top;
  // The compact toolbar is local. Don't format statistics or build details
  // on the tap path until the user actually chooses More → Customer details.
  if (compactCustomers.matches) {
    if (!row.querySelector('.customer-expanded')) row.insertAdjacentHTML('beforeend',customerDetails(user));
  } else paintCustomerRow(row, user, customerFormats().decimal, true);
  if (!previous) return;
  event.preventDefault();
  previous.open = false;
  row.open = true;
  if (!shift) return;
  const sticky = $('#customer-sticky').getBoundingClientRect().bottom;
  const target = Math.max(sticky, Math.min(top, window.innerHeight - 108));
  window.scrollBy({top:row.getBoundingClientRect().top - target, behavior:'instant'});
});
$('#users-body').addEventListener('toggle', event => {
  const row = event.target;
  const user = customerRows.get(row);
  if (user && row.open && !row.querySelector('.customer-expanded')) paintCustomerRow(row, user, customerFormats().decimal);
  if (user && !row.open) closeCustomerInformation(row);
}, true);

function measuredDuration(seconds) {
  if (!Number.isSafeInteger(seconds) || seconds < 0) return '—';
  const hours = Math.floor(seconds/3600);
  const minutes = Math.floor(seconds/60) % 60;
  if (hours) return fill('hoursMinutes', {hours,minutes});
  if (minutes) return fill('minutesOnly', {minutes});
  return fill('elapsedSeconds', {seconds});
}

const disconnectLabels = {user:'disconnectUser', network:'disconnectNetwork', idle:'disconnectIdle',
  timeout:'disconnectTimeout', error:'disconnectError', reconnect:'disconnectReconnect', shutdown:'disconnectShutdown'};
function closeDisconnects(row) {
  row.querySelector('.disconnect-toggle')?.setAttribute('aria-expanded','false');
  const box = row.querySelector('.disconnect-history');
  if (box) { box.hidden = true; box.replaceChildren(); }
}
async function toggleDisconnects(row, button) {
  const box = row.querySelector('.disconnect-history');
  if (!box.hidden) return closeDisconnects(row);
  const account = customerRows.get(row);
  const customerRef = account?.profile_token;
  const username = account?.username;
  const sameAccount = () => customerRef && cachedState?.users.some(item =>
    item.username === username && item.profile_token === customerRef);
  if (!sameAccount()) return toast(t('deleteRefresh'), true);
  button.setAttribute('aria-expanded','true');
  box.hidden = false;
  // Each opening owns a new element. Closing, re-opening or replacing the
  // account removes it, so a late reply cannot paint the next user's history.
  const status = healthRow(box, 'p', t('loading'));
  const current = () => status.isConnected && row.open && box.firstChild === status;
  try {
    const data = await api('/api/users/' + encodeURIComponent(username) + '/disconnects', 'GET', undefined, {customerRef});
    if (!current()) return;
    if (!sameAccount()) return closeDisconnects(row);
    if (data?.available !== true || !Array.isArray(data.events)) throw new Error();
    const events = data.events.slice(0,5);
    if (!events.every(event => healthStamp(event?.at))) throw new Error();
    status.textContent = t(events.length ? 'disconnectScope' : 'disconnectNone');
    if (!events.length) return;
    const list = box.appendChild(document.createElement('ol'));
    for (const event of events) {
      const item = list.appendChild(document.createElement('li'));
      const reason = typeof event.reason === 'string' && Object.hasOwn(disconnectLabels,event.reason)
        ? disconnectLabels[event.reason] : 'monitorDelayUnknown';
      healthRow(item, 'b', t(reason));
      healthRow(item, 'time', healthDate(event.at));
      if (Number.isSafeInteger(event.duration) && event.duration >= 0) {
        healthRow(item, 'small', t('sessionDuration') + ' · ' + measuredDuration(event.duration));
      }
    }
  } catch (error) {
    if (current()) status.textContent = t(error.code === 'customer_changed' ? 'deleteRefresh' : 'disconnectMissing');
  }
}

function showTimestamp(element, epoch) {
  const date = new Date(Number(epoch) * 1000);
  if (!epoch || Number.isNaN(date.getTime())) {
    element.textContent = t('noSessionRecord');
    element.removeAttribute('datetime');
    return;
  }
  element.dateTime = date.toISOString();
  element.textContent = customerFormats().timestamp.format(date);
}

function reportedDevices(data, user, summaryOnly = false) {
  const known = device => device && (device.model || device.platform || device.agent || device.server);
  const devices = (data?.devices || []).filter(known);
  const online = Boolean(data?.sessions);
  if (!online && !devices.length && known(data?.last_device)) devices.push(data.last_device);
  const first = devices.find(device => device.model) || devices[0];
  // The personal setup link describes the browser, never a particular VPN session.
  const needsSetup = devices.some(device => !device.model && /OpenConnect/i.test(device.agent || '')
    && (/^Android\b/i.test(device.platform || '') ||
        (!device.platform && /OpenConnect VPN Agent \(Java\)/i.test(device.agent))));
  const setupModel = needsSetup && user.setup_device_platform === 'Android' ? user.setup_device_model : '';
  const fallback = device => /android|ios|iphone|ipad/i.test([device.platform,device.agent].join(' '))
    ? t('modelNotReported') : device.platform || t('modelNotReported');
  const showSetup = Boolean(setupModel && !first?.model && devices.length === 1 && !(data.sessions > 1));
  const summary = showSetup ? fill('setupModelLabel', { model:setupModel })
    : first?.model || (first && fallback(first)) || (online ? t('modelNotReported') : '');
  if (summaryOnly) return { summary, showSetup };
  const lastModel = online && !first?.model ? data?.last_device?.model : '';
  const remembered = lastModel ? fill('lastReportedModel', { model:lastModel }) : '';
  const details = devices.map((device, index) => {
    const title = device.model || fallback(device);
    const rest = [
      online && devices.length > 1 && fill('sessionIndex', {n:index + 1}),
      device.platform !== title && device.platform, device.agent,
    ].filter(Boolean).join(' · ');
    return { title, rest, live:online ? device : null };
  });
  if (setupModel) details.push({title:setupModel,rest:t('deviceModelFromSetup')});
  if (remembered) details.push({title:remembered,rest:''});
  return { summary, details, showSetup, suggestSetup:needsSetup && !setupModel && Boolean(user.setup_url) };
}
function paintDevices(row, data, user) {
  const summary = row.querySelector('.customer-device');
  const report = reportedDevices(data, user, true);
  summary.classList.toggle('from-setup', report.showSetup);
  setCustomerText(summary, report.summary);
  if (summary.title !== report.summary) summary.title = report.summary;
}

function paintDashboard(users, speedFormat) {
  const now = Date.now() / 1000 + serverOffset;
  const options = customerFormats().integer;
  const summary = customerSummary(users, now);
  const {today,expired,active,keys,connected} = summary;
  let joined = false;
  let online = 0, sessions = 0, closing = 0, total = 0, partialUsage = false, measured = telemetry?.available;
  const usage = telemetry?.users || {};
  for (const name in usage) {
    if (!Object.hasOwn(usage,name)) continue;
    const item = usage[name];
    measured = true;
    total += (item.upload || 0) + (item.download || 0);
    partialUsage ||= item.partial;
    if (!telemetry.available || !item.sessions) continue;
    // Join only live names, once per snapshot or when a new one appears.
    // Always use this sample's counters and never count an unknown account.
    if (!connected.has(name) && !joined) {
      joined = true;
      connected.clear();
      for (const user of users) {
        if (telemetryFor(user)?.sessions) connected.set(user.username,user);
      }
    }
    const user = connected.get(name);
    if (!user) {
      // A late sample for a removed name cannot join this snapshot.
      connected.set(name,null);
      continue;
    }
    online++;
    sessions += item.sessions;
    if (customerAccountStatus(user, now) !== 'active') closing += item.sessions;
  }
  $('#overview-today').textContent = options.format(today);
  $('#overview-expired').textContent = options.format(expired);
  $('#metric-active').textContent = `${options.format(active)} / ${options.format(users.length)}`;
  const partial = telemetry?.coverage_complete === false ? '≥ ' : '';
  const fresh = liveTelemetry();
  $('#metric-online').textContent = fresh ? `${partial}${options.format(online)}` : '—';
  $('#metric-online').classList.toggle('inactive', !fresh || closing > 0);
  $('#metric-closing').hidden = !fresh || !closing;
  $('#metric-closing').textContent = fresh && closing ? fill('closingWarning',{count:closing}) : '';
  const stamp = telemetry?.server_time ? ' · ' + dateText(telemetry.server_time,{timeStyle:'medium'}) : '';
  $('#metric-sessions').textContent = fresh ? fill('sessionsCount', { count:`${partial}${options.format(sessions)}` }) + stamp
    : telemetry?.available ? t('sampleOld') + stamp : t('telemetryUnavailable');
  $('#metric-keys').textContent = options.format(keys);
  const totalRate = fresh && trafficMeasurement?.total;
  $('#metric-key-rates').hidden = !totalRate;
  let rateStatus = fresh && trafficMeasurement?.status ? t(trafficMeasurement.status) : '—';
  if (totalRate) {
    const prefix = totalRate.partial ? '≥ ' : '';
    for (const [direction, arrow, label] of [['download', '↓', 'speedDownload'], ['upload', '↑', 'speedUpload']]) {
      const value = `${prefix}${speedText(totalRate[direction], speedFormat)}`;
      const node = $(`#metric-key-${direction}`);
      node.textContent = `${arrow} ${value}`;
      node.title = `${t(label)} ${value}`;
    }
    rateStatus = totalRate.seconds ? fill('speedWindow', { seconds:Math.round(totalRate.seconds) }) : '';
    if (totalRate.partial) rateStatus = t('partialSpeed');
  }
  const status = $('#metric-key-rate-status');
  status.textContent = rateStatus;
  status.hidden = !rateStatus;
  $('#metric-traffic').textContent = measured ? `${partialUsage ? '≥ ' : ''}${trafficText(total)}` : '—';
  const live = telemetry?.live_traffic;
  $('#metric-live-traffic').textContent = fresh && live
    ? fill('liveTrafficMetric', { traffic:`${live.partial ? '≥ ' : ''}${trafficText(live.upload + live.download)}` }) : '—';
  const memory = telemetry?.memory;
  const meter = $('#memory-meter');
  meter.hidden = !memory?.total;
  meter.value = memory?.total ? memory.used / memory.total * 100 : 0;
  $('#metric-memory').textContent = memory?.total ? trafficText(memory.used) : '—';
  $('#metric-memory-total').textContent = memory?.total
    ? fill('memoryMetricHint', { total:trafficText(memory.total), percent:options.format(Math.round(meter.value)) }) : '—';
  const cpu = telemetry?.cpu;
  const cpuMeter = $('#cpu-meter');
  cpuMeter.hidden = !Number.isFinite(cpu?.percent);
  cpuMeter.value = Number.isFinite(cpu?.percent) ? cpu.percent : 0;
  $('#metric-cpu').textContent = cpuMeter.hidden ? '—' : customerFormats().percent.format(cpu.percent / 100);
  const cpuDetails = [];
  if (cpu?.cores) cpuDetails.push(fill('cpuMetricHint', { count:options.format(cpu.cores) }));
  if (cpu?.window_seconds) cpuDetails.push(fill('cpuAverage', { seconds:options.format(cpu.window_seconds) }));
  $('#metric-cpu-cores').textContent = cpuDetails.join(' · ') || '—';
}

function paintCustomers(users) {
  const view = document.body.dataset.view;
  const speedFormat = customerFormats().decimal;
  if (view === 'customers') {
    const rows = $('#users-body').querySelectorAll('.customer-detail');
    for (const row of rows) {
      const user = customerRows.get(row);
      if (!user || row.dataset.accountStatus !== customerAccountStatus(user)) return renderUsers(users,null,true);
      paintCustomerRow(row, user, speedFormat);
    }
  }
  if (view === 'customers' || view === 'overview') paintDashboard(users, speedFormat);
}

function setCustomerText(element, value) {
  if (element.textContent !== value) element.textContent = value;
}

function paintCustomerRow(row, user, speedFormat, opening = false) {
  const state = connectionFor(user);
  const data = telemetryFor(user);
  if (row.dataset.connection !== state) row.dataset.connection = state;
  const blocked = row.dataset.accountStatus !== 'active';
  const warning = blocked && liveTelemetry() && data?.sessions > 0;
  setCustomerText(row.querySelector('.connection-state'), state === 'disabled' ? t('accountPaused') : t(state));
  setCustomerText(row.querySelector('.customer-term'), warning ? fill('closingWarning',{count:data.sessions})
    : blocked ? (!liveTelemetry() && data?.sessions ? t('sampleOld') : '')
    : user.expires_at ? fill('customerTermLeft', {time:remainingTime(user)}) : remainingTime(user));
  const hasBytes = Boolean(data || telemetry?.recording && telemetry.coverage_complete !== false && telemetry.available);
  setCustomerText(row.querySelector('.traffic-number'), hasBytes
    ? `${data?.partial ? '≥ ' : ''}${trafficText((data?.upload || 0) + (data?.download || 0))}` : '—');
  const rate = state === 'online' ? trafficMeasurement?.users.get(user.username) : null;
  const download = rate ? speedText(rate.download, speedFormat) : '';
  const rateSummary = row.querySelector('.traffic-rate');
  if (rateSummary.hidden !== !rate) rateSummary.hidden = !rate;
  setCustomerText(rateSummary, rate ? `↓ ${download}` : '');
  const title = rate ? `${t('speedDownload')} ${download}` : '';
  if (rateSummary.title !== title) rateSummary.title = title;
  paintDevices(row, liveTelemetry() ? data : null, user);
  if (!row.open && !opening) return;
  const inspecting = row.hasAttribute('data-inspecting');
  if (!row.querySelector('.customer-expanded')) row.insertAdjacentHTML('beforeend', customerDetails(user, inspecting));
  if (compactCustomers.matches && !inspecting) return;
  const count = !liveTelemetry() || (!data?.sessions && telemetry?.coverage_complete === false) ? '—' : data?.sessions || 0;
  row.querySelector('.device-count').textContent = fill('sessionLimitLabel', { count, limit:Number(user.max_same_clients) || 1 });
  const transport = row.querySelector('.session-transport');
  transport.hidden = state !== 'online' || data?.transport_known === false || !Number.isInteger(data?.dtls)
    || data.dtls < 0 || data.dtls > data.sessions;
  transport.textContent = !transport.hidden ? (data.dtls === data.sessions ? 'DTLS/UDP' : data.dtls ? 'DTLS + TLS' : 'TLS/TCP') : '';
  row.querySelector('.time-left').textContent = remainingTime(user);
  const meter = row.querySelector('progress');
  if (meter) {
    const now = Date.now() / 1000 + serverOffset;
    const duration = Math.max(1, user.expires_at - (user.created_at || now));
    meter.value = Math.max(0, Math.min(100, (user.expires_at - now) / duration * 100));
  }
  row.querySelector('.traffic-detail').textContent = hasBytes
    ? `↓ ${trafficText(data?.download)} · ↑ ${trafficText(data?.upload)}` : '—';
  const speed = row.querySelector('.customer-speed');
  speed.hidden = state !== 'online';
  if (!speed.hidden) {
    const hasCounters = (data.counter_count ?? Object.keys(data.live_counters || {}).length) === data.sessions;
    speed.querySelector('.speed-download').textContent = rate
      ? `↓ ${t('speedDownload')} ${download}`
      : t(hasCounters ? 'speedSampling' : 'speedUnavailable');
    const upload = speed.querySelector('.speed-upload');
    upload.hidden = !rate;
    upload.textContent = rate ? `↑ ${t('speedUpload')} ${speedText(rate.upload, speedFormat)}` : '';
    const sampleWindow = speed.querySelector('.speed-window');
    sampleWindow.hidden = !rate;
    sampleWindow.textContent = rate ? fill('speedWindow', { seconds:Math.round(rate.seconds) }) : '';
  }
  showTimestamp(row.querySelector('.last-disconnect'), data?.disconnected_at);
  showTimestamp(row.querySelector('.last-connect'), data?.connected_at);
}

let telemetryRequest = null;
let accountRevision = 0;
function resetChangedAccounts(users) {
  if (!cachedState?.users) return false;
  const previous = new Map(cachedState.users.map(user => [user.username, user]));
  if (previous.size === users.length && users.every(user => {
    const old = previous.get(user.username);
    return old && old.created_at === user.created_at && old.profile_token === user.profile_token;
  })) return false;

  // A reused username must never inherit a previous response or its speed sample.
  accountRevision++;
  if (document.body.dataset.view !== 'customers') $('#users-body').replaceChildren();
  telemetry = telemetryRequest = trafficMeasurement = null;
  telemetryAt = 0;
  rateSources.clear();
  return true;
}
function refreshTelemetry() {
  if (telemetryRequest) return telemetryRequest;
  if (document.hidden || !cachedState || !['customers','overview'].includes(document.body.dataset.view)) return;
  const revision = accountRevision;
  telemetryRequest = loadTelemetry(revision).finally(() => {
    if (revision === accountRevision) telemetryRequest = null;
  });
  return telemetryRequest;
}

async function loadTelemetry(revision) {
  try {
    const started = Date.now();
    const result = await api('/api/telemetry');
    if (revision !== accountRevision) return false;
    if (!result.server_time || !telemetry?.server_time || result.server_time > telemetry.server_time) {
      telemetryAt = started;
      if (result.server_time) serverOffset = result.server_time - started / 1000;
    } else if (result.server_time < telemetry.server_time) {
      throw new Error('Older telemetry sample');
    }
    trafficMeasurement = fleetTrafficRates(result);
    telemetry = result;
    armStaleTimer();
    armExpiryTimer();
  } catch {
    if (revision !== accountRevision) return false;
    telemetry = null;
    trafficMeasurement = null;
    rateSources.clear();
  }
  refreshCustomerRows();
  if (clientHistoryUser && $('#client-history-dialog').open) renderClientHistory(clientHistoryUser);
  return Boolean(telemetry?.available);
}

function refreshCustomerRows() {
  const users = cachedState?.users || [];
  // Live filters and traffic ordering can change membership between snapshots.
  if (document.body.dataset.view === 'customers' && (customerTrafficFirst || $('#customer-filter').value !== 'all')) {
    const info = currentCustomerPage(users,true);
    const rows = $('#users-body').querySelectorAll('.customer-detail');
    if (rows.length !== info.rows.length || info.rows.some((user, i) => customerRows.get(rows[i]) !== user)) {
      return renderUsers(users, info, true);
    }
    renderCustomerPager(info);
  }
  const restore = rememberCustomerPosition();
  paintCustomers(users);
  restore?.();
}

let cachedState = null;
function compactServiceLogs(logs) {
  if (!logs) return '';
  const groups = [];
  for (const line of String(logs).trimEnd().split('\n')) {
    const previous = groups[groups.length - 1];
    if (previous && previous.line === line && line.trim()) previous.count++;
    else groups.push({line,count:1});
  }
  return groups.map(({line,count}) => count > 1 ? line + ' (' + fill('repeatedLog',{count}) + ')' : line).join('\n');
}
function renderServiceSummary(data) {
  const pending = data.service_deferred;
  const active = data.service?.active;
  $('#service-status').textContent = pending ? t('loading') : active === 'active' ? t('active') : active || t('unknown');
  $('#service-dot').classList.toggle('online', active === 'active');
  $('#service-since').textContent = pending ? t('checkingService') : data.service?.since || t('serviceStartUnknown');
  $('#logs-output').textContent = pending ? t('loading') : compactServiceLogs(data.logs) || t('noLogs');
  const summary = data.log_summary;
  $('#log-summary').hidden = !summary?.udp_warnings;
  $('#log-summary').textContent = summary?.udp_warnings ? fill('qualityLogs',{window:summary.window,count:summary.udp_warnings}) : '';
}

let pendingServiceState = null;
async function loadVisibleService() {
  const state = cachedState;
  if (!state?.service_deferred || pendingServiceState === state ||
      !['overview','logs'].includes(document.body.dataset.view)) return;
  pendingServiceState = state;
  renderServiceSummary(state);
  try {
    const summary = await api('/api/state/service');
    if (state !== cachedState) return;
    if (!summary?.service?.active) throw new Error();
    // Never replay an earlier customer list or replace in-progress settings.
    state.service = summary.service;
    state.logs = summary.logs;
    state.log_summary = summary.log_summary;
    delete state.service_deferred;
    renderServiceSummary(state);
  } catch {
    if (state === cachedState) {
      $('#service-status').textContent = $('#logs-output').textContent = t('unknown');
      $('#service-since').textContent = t('serviceStartUnknown');
    }
  } finally {
    if (pendingServiceState === state) pendingServiceState = null;
  }
}

function renderState(data) {
  const fresh = data !== cachedState;
  if (fresh) resetChangedAccounts(data.users || []);
  if (fresh) reconcileTunnelProbes(cachedState?.tunnel_policy, data.tunnel_policy);
  cachedState = data;
  armExpiryTimer();
  const settings = data.settings || {};
  renderTunnelAccess();
  renderUsers(data.users || []);
  renderActivityTypes(data.events || []);
  renderEvents(data.events || []);
  renderServiceSummary(data);
  void loadVisibleService();
  $('#domain-warning').classList.toggle('hidden', Boolean(settings.domain));
  const authMissing = !settings.auth_file_exists;
  $('#auth-warning').classList.toggle('hidden', !authMissing);
  $('#auth-path').textContent = settings.auth_passwd || 'ocserv';
  const routing = settings.dns_routing || {};
  settingStatus('settings-network', t(routing.enabled ? 'smartDnsEnabled':'smartDnsDisabled'));
  let subscription = '—';
  if (settings.subscription_base_url) {
    try { subscription = new URL(settings.subscription_base_url).host; } catch { /* No invalid URL preview. */ }
  }
  settingStatus('settings-sub', subscription);
  renderRetention(data.expiry_retention);
  $('#repair-whatsapp-dns').classList.toggle('hidden', Boolean(routing.enabled));
  $('#smart-dns-status').textContent = routing.enabled ? `${t('smartDnsEnabled')} · ${routing.client_dns || ''}` : t('smartDnsDisabled');
  renderBackupSettings(settings.telegram_backup || {}, fresh);
  $('#subscription-warning').classList.toggle('hidden', Boolean(settings.subscription_base_url));
  $('#shared-profile').hidden = !data.shared_setup_url;
  // A language change repaints translated labels from the existing snapshot.
  // Leave the actual inputs alone, including incomplete DNS rules and ports.
  if (fresh) {
    $('#dns-input').value = (settings.dns || []).join('\n');
    $('#dns-routing-defaults').value = (routing.default_upstreams || []).join('\n');
    $('#dns-routing-rules').value = JSON.stringify(routing.rules || [], null, 2);
    $('#subscription-base').value = settings.subscription_base_url || '';
    $('#primary-host').value = settings.primary_host || settings.domain || '';
    $('#primary-port').value = settings.primary_port || settings.port || 443;
    $('#backup-host').value = settings.backup_host || '';
    $('#backup-port').value = settings.backup_port || settings.port || 443;
    $('#active-endpoint').value = settings.active_endpoint || 'primary';
    updateEndpointChoice();
  }
  const endpoints = settings.endpoints || [];
  const format = endpoint => {
    const host = endpoint.host.includes(':') ? `[${endpoint.host}]` : endpoint.host;
    return Number(endpoint.port) === 443 ? host : `${host}:${endpoint.port}`;
  };
  $('#node-published-address').textContent = endpoints[0] ? format(endpoints[0]) : '';
  $('#node-published-backup').textContent = endpoints[1] ? format(endpoints[1]) : t('profileNoBackup97');
  $('#node-published-endpoint').hidden = !endpoints[0];
}

async function load({ waitForTelemetry = false } = {}) {
  const refreshButton = $('#refresh');
  refreshButton?.classList.add('is-loading');
  const version = tunnelRecheckVersion;
  try {
    const opening = !cachedState;
    const deferService = document.body.dataset.view === 'customers';
    const snapshot = {};
    const data = await api('/api/state', 'GET', undefined, {deferService, snapshot});
    if (version !== tunnelRecheckVersion || (opening && deferService && cachedState)) return false;
    renderState(data);
    if (snapshot.tag && Array.isArray(data.users)) {
      customerTags81.set(data,{tag:snapshot.tag,users:data.users,policy:data.tunnel_policy});
    }
    if (document.body.dataset.view === 'settings') void loadSnapshots();
    const request = refreshTelemetry();
    if (waitForTelemetry) return Boolean(await request);
  } catch (error) {
    toast(error.message, true);
    return null;
  }
  finally { refreshButton?.classList.remove('is-loading'); }
}

let customerSyncRequest = null;
// Compare the scalar fields and ordered node/tunnel arrays by value. Future
// nested structures force a refresh rather than hiding a changed grant.
function sameCustomerRecords(previous, next) {
  if (previous.length !== next.length) return false;
  for (let i = 0; i < next.length; i++) {
    const before = previous[i], after = next[i];
    const keys = Object.keys(after);
    if (keys.length !== Object.keys(before).length) return false;
    for (const key of keys) {
      if (!Object.hasOwn(before, key)) return false;
      const a = before[key], b = after[key];
      if (key === 'pending_move' && a && b && JSON.stringify(a) === JSON.stringify(b)) continue;
      if (a !== b && !(Array.isArray(a) && Array.isArray(b) && a.length === b.length &&
          a.every((value,index) => value === b[index]))) return false;
    }
  }
  return true;
}

// A validator is useful only for the in-memory customer list that received it.
const customerTags81 = new WeakMap();
async function syncCustomers({ force = false, reportError = false } = {}) {
  if (customerSyncRequest) return customerSyncRequest;
  if (document.hidden || !cachedState || !['customers','overview','nodes'].includes(document.body.dataset.view)) return false;
  if (!force && (document.querySelector('dialog.modal[open]') || $('#users-body').querySelector('.customer-more-menu:not([hidden])'))) return false;
  customerSyncRequest = (async () => {
    try {
      const before = cachedState;
      const previous = customerTags81.get(before);
      const snapshot = {tag:previous && previous.users === before.users && previous.policy === before.tunnel_policy
        ? previous.tag : null};
      const result = await api('/api/customers','GET',undefined,{snapshot});
      if (before !== cachedState) return false;
      if (result === null && snapshot.tag) return true;
      const users = result.users || [];
      // A background poll can start *before* the menu opens. Do not replace
      // its live draft for incidental changes. Never defer a changed account,
      // expiry, grant or policy revision. Preview and commit still revalidate.
      const editor = !force && $('#users-body .customer-access');
      if (editor && before.tunnel_policy?.revision === result.tunnel_policy?.revision) {
        const original = customerRows.get(editor.closest('.customer-detail'));
        const current = original && users.find(item => item.username === original.username);
        const grants = user => [user.profile_token,user.favorite_id,user.status,user.expires_at,
          user.setup_url,user.pending_move,user.node_all,user.nodes,user.tunnel_all,user.tunnels,user.tunnel];
        if (current && JSON.stringify(grants(current)) === JSON.stringify(grants(original))) return false;
      }
      if (result.tunnel_editors) cachedState.tunnel_editors = result.tunnel_editors;
      if (Array.isArray(result.node_directory)) cachedState.node_directory = result.node_directory;
      if (!sameCustomerRecords(cachedState.users || [], users)
          || JSON.stringify(cachedState.tunnel_policy) !== JSON.stringify(result.tunnel_policy)) {
        const replaced = resetChangedAccounts(users);
        reconcileTunnelProbes(cachedState.tunnel_policy, result.tunnel_policy);
        cachedState.users = users;
        armExpiryTimer();
        cachedState.tunnel_policy = result.tunnel_policy;
        renderTunnelAccess();
        renderUsers(users,null,true);
        if (replaced) await refreshTelemetry();
      }
      if (before === cachedState) customerTags81.set(before,{tag:snapshot.tag,users:before.users,policy:before.tunnel_policy});
      return true;
    } catch (error) {
      if (reportError) toast(error.message, true);
      return false;
    } finally {
      customerSyncRequest = null;
    }
  })();
  return customerSyncRequest;
}

function setExpiryInputs(modeSelect, daysWrap, dateWrap, daysInput, dateInput) {
  const mode = modeSelect.value;
  const takesDays = mode === 'days' || mode === 'extend';
  daysWrap.classList.toggle('hidden', !takesDays);
  dateWrap.classList.toggle('hidden', mode !== 'date');
  daysInput.disabled = !takesDays;
  dateInput.disabled = mode !== 'date';
  daysInput.required = takesDays;
  dateInput.required = mode === 'date';
}

function toLocalExpiryTimestamp(dateValue) {
  if (!dateValue) throw new Error(t('dateRequired'));
  const [year, month, day] = dateValue.split('-').map(Number);
  const timestamp = Math.floor(new Date(year, month - 1, day, 23, 59, 59).getTime() / 1000);
  if (!Number.isFinite(timestamp)) throw new Error(t('dateRequired'));
  return timestamp;
}

function expiryPayload(mode, days, dateValue) {
  if (mode === 'unlimited') return { expires_at: null };
  if (mode === 'date') return { expires_at: toLocalExpiryTimestamp(dateValue) };
  const value = Number(days);
  if (!Number.isInteger(value) || value < 1 || value > 3650) throw new Error(t('expiryInvalid'));
  return { days: value };
}

function setBusy(button, busy) {
  button.disabled = busy;
  button.classList.toggle('is-loading', busy);
}

$('#language-select').onchange = (event) => {
  language = panelLanguage(event.target.value);
  localStorage.setItem('oc-language', language);
  applyLanguage();
};

const themeButton = $('#theme-toggle');
function setTheme(theme) {
  document.body.dataset.theme = theme;
  localStorage.setItem('oc-theme', theme);
  themeButton.querySelector('span').textContent = theme === 'dark' ? t('lightTheme') : t('darkTheme');
  themeButton.firstChild.textContent = theme === 'dark' ? '☼ ' : '☾ ';
}
setTheme(localStorage.getItem('oc-theme') || 'dark');
themeButton.onclick = () => setTheme(document.body.dataset.theme === 'dark' ? 'light' : 'dark');

const presenceDialog = $('#presence-dialog');

// Keep a single, short-lived receipt in this tab. The only persisted copy
// preference is a mode name. Never put secrets in storage or HTML attributes.
let credentialReceipt = null;
let receiptTimer;
function clearCredentialReceipt() {
  clearTimeout(receiptTimer);
  credentialReceipt = null;
  $('#credential-receipt').hidden = true;
  $('#credential-title').textContent = $('#credential-status').textContent = '';
  $('#credential-fallback').value = '';
  $('#credential-fallback').hidden = true;
}
window.addEventListener('pagehide', clearCredentialReceipt);
$('#credential-dismiss').onclick = clearCredentialReceipt;
const copyPreference = $('#credential-auto');
let autoCopyMode = 'separate';
try { autoCopyMode = localStorage.getItem('oc-credential-copy') || 'separate'; }
catch { /* Storage is optional. */ }
function syncCopyPreference() {
  copyPreference.value = autoCopyMode;
  if (!copyPreference.value) copyPreference.value = 'separate';
  $('#credential-hint').hidden = copyPreference.value !== 'separate';
}
copyPreference.onchange = () => {
  autoCopyMode = copyPreference.value;
  try { localStorage.setItem('oc-credential-copy', autoCopyMode); }
  catch { /* Retain the selection for this page. */ }
  $('#credential-hint').hidden = copyPreference.value !== 'separate';
};
syncCopyPreference();

function customerMessage(receipt, choice) {
  if (choice === 'both') return customerMessage(receipt, 'tk') + '\n\n' + customerMessage(receipt, 'ru');
  const lang = choice === 'panel' ? receipt.panelLanguage : choice;
  const link = new URL(receipt.url, location.href);
  link.searchParams.set('lang', lang);
  const values = {user:receipt.user, password:receipt.password, limit:receipt.limit, url:link.href};
  // Substitute once: passwords may contain dollar signs or template braces.
  return words[lang].copyCredentials.replace(/\{(user|password|limit|url)\}/g, (_, key) => values[key]);
}
async function copyCustomerMessage(mode, automatic) {
  const receipt = credentialReceipt;
  if (!receipt || receipt.busy) return;
  const status = $('#credential-status');
  const fallback = $('#credential-fallback');
  fallback.value = '';
  fallback.hidden = true;
  if (mode === 'off') {
    status.textContent = t('credentialManual');
    return;
  }
  receipt.busy = true;
  const separate = mode === 'separate';
  let success = true;
  let text;
  try {
    for (const choice of separate ? ['tk','ru'] : [mode]) {
      if (receipt !== credentialReceipt) return;
      text = customerMessage(receipt, choice);
      if (document.hidden) { success = false; break; }
      try { await copyText(text); }
      catch { success = false; }
    }
    if (receipt !== credentialReceipt) return;
    if (success) {
      const label = separate ? '' : $('#credential-receipt [data-credential="' + mode + '"]').textContent;
      status.textContent = separate ? t('credentialDoubleDone') : fill('credentialDone', {choice:label});
    } else if (automatic) {
      status.textContent = t('credentialRetry');
    } else {
      // Only reveal selectable text when the administrator explicitly tried
      // to copy this specific version and the browser refused the write.
      status.textContent = t('credentialFallback');
      fallback.value = text;
      fallback.hidden = false;
      fallback.select();
    }
  } finally { receipt.busy = false; }
}
$('#credential-receipt').addEventListener('click', event => {
  const button = event.target.closest('button[data-credential]');
  if (button) void copyCustomerMessage(button.dataset.credential, false);
});
function offerCustomerMessage(receipt, mode) {
  clearCredentialReceipt();
  if (!receipt.url || document.body.dataset.view !== 'customers') return;
  credentialReceipt = receipt;
  receiptTimer = setTimeout(clearCredentialReceipt, 120000);
  $('#credential-title').textContent = fill('credentialTitle', {user:receipt.user});
  $('#credential-receipt [data-credential="panel"]').hidden = mode !== 'panel';
  $('#credential-receipt').hidden = false;
  $('#customers').scrollIntoView({block:'start'});
  return copyCustomerMessage(mode, true);
}

const viewTitles = { overview:'overview', customers:'customers', nodes:'nodesTitle', settings:'settings', logs:'activity' };
function showView(name, updateHash = true) {
  if (!Object.hasOwn(viewTitles, name)) name = 'customers';
  if (name !== 'customers') clearCredentialReceipt();
  if (document.body.dataset.view === 'settings' && name !== 'settings') {
    clearBackupSecrets();
    for (const group of settingGroups) group.open = false;
    settingSearch.value = '';
    searchSettings();
    deviceMeasurement?.abort('stopped');
  }

  document.body.dataset.view = name;
  void loadVisibleService();
  $('#view-title').textContent = t(viewTitles[name]);
  document.querySelectorAll('.nav-link').forEach((link) => link.classList.toggle('active', link.hash === `#${name}`));
  if (['customers','overview'].includes(name) && cachedState) {
    if (name === 'customers' && customerListDirty) renderUsers(cachedState.users || []);
    else refreshCustomerRows();
    if (expiryDueOnReturn) onCustomerExpiry();
    else if (customerRefreshSeconds) void runCustomerRefresh(false);
  }
  if (name === 'nodes') void loadNodes();
  // Deep links can enter before the monitor controls have initialized.
  if (name === 'overview' || name === 'settings') queueMicrotask(() => {
    if (name !== document.body.dataset.view) return;
    if (!healthReport || Date.now() - healthLoadedAt > 60000) void loadHealth();
    else renderHealth();
    if (name === 'overview' && cachedState) void refreshBackupSummary();
  });
  if (name === 'settings') {
    void loadDiagnosticTargets();
    if (cachedState) void loadSnapshots();
    if ($('#telegram-backups').open && cachedState) void refreshBackupSummary();
  }
  $('#panel-menu').open = false;
  if (updateHash && location.hash !== `#${name}`) history.replaceState(null, '', `#${name}`);
}
document.querySelectorAll('.nav-link').forEach((link) => link.onclick = (event) => { event.preventDefault(); showView(link.hash.slice(1)); });
window.addEventListener('hashchange', () => showView(location.hash.slice(1), false));
const panelMenu = $('#panel-menu');
document.addEventListener('pointerdown', event => { if (!panelMenu.contains(event.target)) panelMenu.open = false; });
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && panelMenu.open) {
    panelMenu.open = false;
    panelMenu.querySelector('summary').focus();
  }
});
showView(location.hash.slice(1) || 'customers');

$('#show-add').onclick = () => {
  clearCredentialReceipt();
  $('#add-form-wrap').classList.toggle('hidden');
  if (!$('#add-form-wrap').classList.contains('hidden')) {
    $('#add-form [name=max_same_clients]').value = '1';
    void loadNewServerNodes();
    renderNewTunnel(true);
    $('#customers').scrollIntoView({block:'start',behavior:'auto'});
    $('#add-form input[name="username"]').focus();
  }
};
$('#cancel-add').onclick = () => $('#add-form-wrap').classList.add('hidden');
$('#new-expiry-mode').onchange = () => setExpiryInputs($('#new-expiry-mode'), $('#new-days-wrap'), $('#new-date-wrap'), $('#add-form [name="days"]'), $('#add-form [name="expiry_date"]'));
function randomCharacters(alphabet, length) {
  // Only accept complete multiples of the alphabet size to avoid modulo bias.
  const limit = 256 - (256 % alphabet.length);
  const bytes = crypto.getRandomValues(new Uint8Array(length + 16));
  let result = '';
  for (const byte of bytes) {
    if (byte < limit) result += alphabet[byte % alphabet.length];
    if (result.length === length) return result;
  }
  throw new Error(t('credentialFailed'));
}

function generateCredentials(pair) {
  if ($('#add-form [type="submit"]').disabled) return;
  const username = $('#new-username'), password = $('#new-password');
  try {
    if (!pair) {
      password.value = randomCharacters('ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%', 24);
      return;
    }
    // Keep digits together for phone keyboards. Never derive the password from the username.
    const simple = count => randomCharacters('acdefhjkmnprtuvwxy', count) + randomCharacters('23456789', 4);
    const used = new Set((cachedState?.users || []).map(user => user.username.toLowerCase()));
    used.add(username.value.trim().toLowerCase());
    for (let attempt = 0; attempt < 12; attempt++) {
      const name = simple(4);
      if (used.has(name)) continue;
      const secret = simple(13);
      if (secret === password.value) continue;
      username.value = name;
      password.value = secret;
      return;
    }
  } catch { /* Leave both inputs intact if Web Crypto is unavailable. */ }
  toast(t('credentialFailed'), true);
}
$('#generate-credentials').onclick = () => generateCredentials(true);
$('#generate-password').onclick = () => generateCredentials(false);

async function copyText(value) {
  try { await navigator.clipboard.writeText(value); }
  catch {
    const input = document.createElement('textarea'); input.value = value; input.style.position = 'fixed'; input.style.opacity = '0'; document.body.appendChild(input); input.select();
    try { if (!document.execCommand('copy')) throw new Error(t('clipboardUnavailable')); }
    catch { throw new Error(t('clipboardUnavailable')); }
    finally { input.remove(); }
  }
}

$('#copy-shared-profile').onclick = async () => {
  const url = cachedState?.shared_setup_url;
  if (!url) return;
  try {
    await copyText(url);
    toast(t('sharedProfileCopied'));
  } catch (error) {
    toast(error.message, true);
  }
};

async function closeModal(dialog) {
  if (!dialog.open || dialog.classList.contains('is-closing')) return;
  dialog.classList.add('is-closing');
  const animations = typeof dialog.getAnimations === 'function' ? dialog.getAnimations() : [];
  await Promise.race([Promise.allSettled(animations.map(animation => animation.finished)), new Promise(resolve => setTimeout(resolve, 350))]);
  if (dialog.open) dialog.close();
  dialog.classList.remove('is-closing');
}

for (const dialog of document.querySelectorAll('dialog.modal')) {
  const canDismiss = () => !dialog.classList.contains('is-closing') && !dialog.hasAttribute('data-busy') && (dialog.id === 'limit-dialog'
    ? !dialog.querySelector('#limit-cancel').disabled : !dialog.querySelector('[type="submit"]:disabled'));
  const outside = event => {
    const rect = dialog.getBoundingClientRect();
    return event.target === dialog && (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom);
  };
  let beganOutside = false;
  dialog.addEventListener('pointerdown', event => { beganOutside = outside(event); });
  dialog.addEventListener('pointercancel', () => { beganOutside = false; });
  dialog.addEventListener('click', event => {
    if (beganOutside && outside(event) && canDismiss()) void closeModal(dialog);
    beganOutside = false;
  });
  dialog.addEventListener('close', () => { beganOutside = false; });
  dialog.addEventListener('cancel', event => { event.preventDefault(); if (canDismiss()) void closeModal(dialog); });
}

// The assignment list answers who can use an entry. The live inventory
// answers where each connection actually arrived, including multiple sessions.
let presenceView = null;
const presenceLabels = {active:'activeUsers', online:'onlineNow', keys:'totalKeys'};

function labelPresenceButtons() {
  for (const button of document.querySelectorAll('[data-presence]')) {
    button.title = t('presenceTitle') + ' · ' + t(presenceLabels[button.dataset.presence]);
    button.setAttribute('aria-label', button.title);
  }
  for (const [id,label] of [['refresh','refresh'],['close','presenceClose'],['search','presenceSearch']]) {
    $('#presence-' + id).setAttribute('aria-label',t(label));
  }
}

// Browser HTTPS measurements never use client-provided URLs or a gateway worker.
let deviceMeasurement = null;
const qualityNumber = value => Number.isFinite(value)
  ? value.toLocaleString(locale(), {maximumFractionDigits:2}) : '—';
const qualityMs = value => Number.isFinite(value) ? qualityNumber(value) + ' ms' : '—';
function qualityTable(rows) {
  return '<dl>' + rows.map(([key,value,check]) =>
    '<dt>' + escapeHtml(t(key)) + '</dt><dd' + (check ? ' class="check"' : '') + '>' + escapeHtml(value) + '</dd>'
  ).join('') + '</dl>';
}

async function deviceRequest(mode, signal, body) {
  const response = await fetch('/api/diagnostics/device/' + mode, {
    method:'POST', cache:'no-store', credentials:'same-origin', redirect:'error', signal,
    headers:{'X-CSRF-Token':csrf, 'Content-Type':'application/octet-stream'}, body
  });
  if (!response.ok) throw new Error('probe');
  if (mode === 'upload') {
    if ((await response.json()).received !== body.byteLength) throw new Error('upload size');
    return body.byteLength;
  }
  const bytes = (await response.arrayBuffer()).byteLength;
  if (bytes !== (mode === 'ping' ? 32 : 524288)) throw new Error('download size');
  return bytes;
}

async function measureDevice() {
  if (deviceMeasurement) return;
  const controller = new AbortController();
  deviceMeasurement = controller;
  const result = $('#device-probe-result');
  const start = $('#device-probe-start');
  const cancel = $('#device-probe-cancel');
  setBusy(start, true);
  cancel.hidden = false;
  result.textContent = t('qualityWait');
  const timeout = setTimeout(() => controller.abort('timeout'), 45000);
  try {
    await deviceRequest('ping',controller.signal);
    const delays = [];
    for (let i = 0; i < 7; i++) {
      const began = performance.now();
      await deviceRequest('ping',controller.signal);
      delays.push(performance.now() - began);
    }
    const variation = delays.slice(1).reduce((sum,d,i) => sum + Math.abs(d - delays[i]),0) / (delays.length - 1);
    const median = delays.sort((a,b) => a - b)[3];
    const payload = new Uint8Array(131072);
    crypto.getRandomValues(payload.subarray(0,65536));
    crypto.getRandomValues(payload.subarray(65536));
    const rates = [];
    for (const mode of ['download','upload']) {
      result.textContent = t(mode === 'download' ? 'qualityDown' : 'qualityUp') + ' · ' + t('qualityWait');
      const began = performance.now();
      let bytes = 0;
      for (let i = 0; i < 4; i++) bytes += await deviceRequest(mode,controller.signal,mode === 'upload' ? payload : undefined);
      const ms = performance.now() - began;
      if (ms <= 0) throw new Error('timer');
      rates.push(qualityNumber(bytes * 8 / (ms * 1000)) + ' Mbps');
    }
    result.innerHTML = qualityTable([['qualityRtt','HTTPS · ' + qualityMs(median)],['qualitySpread',qualityMs(variation)],
      ['qualityDown',rates[0]],['qualityUp',rates[1]]]);
  } catch {
    result.textContent = t(controller.signal.reason === 'stopped' ? 'deviceCancelled' : 'probeProblem');
  } finally {
    clearTimeout(timeout);
    deviceMeasurement = null;
    setBusy(start,false);
    cancel.hidden = true;
  }
}
$('#device-probe-start').onclick = measureDevice;
$('#device-probe-cancel').onclick = () => deviceMeasurement?.abort('stopped');
document.addEventListener('visibilitychange',() => {
  if (document.hidden) deviceMeasurement?.abort('stopped');
});

function qualityDetails(detail) {
  const items = [];
  if (Number.isInteger(detail?.dtls) && Number.isInteger(detail?.tls)) items.push(t('flowHandshake') + ' · DTLS ' + detail.dtls + ' · TLS ' + detail.tls);
  if (detail?.mtus?.length) items.push('MTU ' + [...new Set(detail.mtus)].join(' / '));
  return items.join(' · ');
}

// Compare only consecutive observations on the same entry and account.
// A changed mix is not proof of a dropped session or a specific device switching.
function trackTransports(view, report) {
  const next = new Map();
  if (view.report?.revision !== report?.revision) view.transports = null;
  for (const server of report?.servers || []) {
    if (!server.available) continue;
    for (const [name,info] of Object.entries(server.details || {})) {
      if (!Number.isInteger(info.dtls) || !Number.isInteger(info.tls)) continue;
      const key = server.id + '/' + name;
      const last = view.transports?.get(key);
      const mix = info.dtls + '/' + info.tls;
      const total = info.dtls + info.tls;
      const at = last?.total !== total ? null : last.mix !== mix ? Date.now() : last.at;
      next.set(key,{mix,total,at});
    }
  }
  view.transports = next;
}

const qualityDialog = $('#client-probe-dialog');
let qualitySelection = null;
// No account data or samples in browser storage. Discard the pair on close,
// account change, ambiguous identity or any failed measurement.
let qualityPair = null;
const flowMode = sample => ({dtls:'DTLS/UDP',tls:'TLS/TCP'})[sample.negotiated] || '';
function flowSummary(sample) {
  const flow = sample.flow;
  if (!flow || !(flow.duration_ms > 0) || !Number.isSafeInteger(flow.down_bytes)
      || !Number.isSafeInteger(flow.up_bytes) || flow.down_bytes < 0 || flow.up_bytes < 0) return null;
  const state = ({both:'flowBoth',down_only:'flowDown',up_only:'flowUp',idle:'flowIdle'})[flow.state];
  if (!state) return null;
  const rate = value => qualityNumber(value * 8 / flow.duration_ms / 1000) + ' Mbps';
  return {state, rates:'↓ ' + rate(flow.down_bytes) + '  ↑ ' + rate(flow.up_bytes),
    duration:qualityNumber(flow.duration_ms / 1000) + ' s'};
}
function flowRows(sample) {
  const rows = [];
  if (flowMode(sample)) rows.push(['flowHandshake',flowMode(sample)]);
  const brief = flowSummary(sample);
  if (!brief) return [...rows,['flowWindow',t('flowUnknown')]];
  const f = sample.flow;
  rows.push(['flowWindow',t(brief.state) + ' · ' + brief.duration,brief.state !== 'flowBoth'],
    ['flowTun',trafficText(f.down_bytes) + ' / ' + trafficText(f.up_bytes)]);
  if ([f.tcp_sent_bytes,f.tcp_received_bytes].every(n => Number.isSafeInteger(n) && n >= 0))
    rows.push(['flowTcp',trafficText(f.tcp_sent_bytes) + ' / ' + trafficText(f.tcp_received_bytes)]);
  return rows;
}
function compareFlows(data, result) {
  const single = data.status === 'ok' && data.total === 1 && data.tested === 1 && data.samples.length === 1;
  const sample = single ? data.samples[0] : null;
  const mode = sample && flowMode(sample);
  const summary = mode && flowSummary(sample);
  if (!summary) { qualityPair = null; return; }
  const now = performance.now();
  const previous = qualityPair;
  qualityPair = {mode, rates:summary.rates, at:now};
  if (!previous || previous.mode === mode || now - previous.at > 180000) return;
  const title = document.createElement('strong');
  title.textContent = t('flowCompare');
  result.append(title);
  result.insertAdjacentHTML('beforeend',qualityTable([previous,qualityPair].map(row => [row.mode,row.rates])));
}
function renderVideoProbe(data, result) {
  const v = data.video;
  const verdicts = {ok:'videoProbeOk', smaller:'videoProbeSmaller', unstable:'videoProbeUnstable', inconclusive:'videoProbeUnknown'};
  const sizeOK = n => Number.isInteger(n) && n >= 576 && n <= 1500;
  const valid = data.status === 'ok' && data.total === 1 && data.tested === 1 && v
    && ['dtls','tls'].includes(v.negotiated) && Object.hasOwn(verdicts,v.verdict)
    && sizeOK(v.mtu) && Array.isArray(v.sizes) && v.sizes.length > 0 && v.sizes.length <= 5
    && v.sizes.every(row => row && (row.size === 84 || (sizeOK(row.size) && row.size <= v.mtu))
      && row.sent === 4 && (row.received === null || (Number.isInteger(row.received) && row.received >= 0 && row.received <= row.sent)))
    && (v.confirmed_mtu === null || (sizeOK(v.confirmed_mtu) && v.sizes.some(row =>
      row.size === v.confirmed_mtu && row.received === row.sent)));
  if (!valid) {
    result.textContent = t(data.reason === 'single' ? 'videoProbeSingle' : 'qualityChanged');
    return;
  }
  const rate = value => Number.isSafeInteger(value) && value >= 0
    ? (value / 1e6).toLocaleString(locale(), {maximumFractionDigits:3}) + ' Mbps' : t('flowUnknown');
  const rows = [['flowHandshake',flowMode(v)], ['MTU',v.mtu + ' B'],
    ['videoProbeTun',rate(v.down_bps)], ['videoProbeTcp',rate(v.tcp_bps)]];
  for (const {size,sent,received} of v.sizes)
    rows.push([size + ' B',received === null ? t('flowUnknown') : received + ' / ' + sent,received !== null && received < sent]);
  rows.push(['videoProbeMax',v.confirmed_mtu === null ? '—' : v.confirmed_mtu + ' B']);
  result.textContent = t(verdicts[v.verdict]);
  result.insertAdjacentHTML('beforeend',qualityTable(rows));
  const note = document.createElement('p');
  note.className = 'muted';
  note.textContent = t('videoProbeNote');
  result.append(note);
}
const sessionProbe = $('#client-probe-start');
const videoProbe = $('#client-probe-video');
function setProbeBusy(button) {
  for (const control of [sessionProbe,videoProbe]) {
    setBusy(control,control === button);
    control.disabled = Boolean(button);
  }
}
$('#presence-list').addEventListener('click', event => {
  const control = event.target.closest('[data-probe-user]');
  if (!control || qualityDialog.open || presenceView?.mode !== 'online') return;
  const username = control.dataset.probeUser;
  const gateway = control.closest('[data-server]').dataset.server;
  const server = presenceView.report?.servers.find(row => row.id === gateway);
  const account = cachedState?.users.find(row => row.username === username);
  if (!account?.profile_token || !server?.available || !server.users[username]) return;
  qualityPair = null;
  qualitySelection = {username,expected_profile:account.profile_token,gateway};
  const heading = $('#client-probe-target');
  heading.textContent = [username,server.host || t('presenceLocal')].join(' · ');
  const info = qualityDetails(server.details?.[username]);
  if (info) {
    const snapshot = document.createElement('span');
    snapshot.textContent = ' · ' + info;
    heading.append(snapshot);
  }
  $('#client-probe-result').replaceChildren();
  setProbeBusy(null);
  qualityDialog.showModal();
});
$('#client-probe-close').onclick = () => closeModal(qualityDialog);
qualityDialog.addEventListener('close', () => {
  if (qualityDialog.open) return;
  qualitySelection = qualityPair = null;
  $('#client-probe-target').textContent = '';
  $('#client-probe-result').replaceChildren();
});
sessionProbe.onclick = videoProbe.onclick = async function() {
  const selection = qualitySelection;
  if (!selection || this.disabled || !qualityDialog.open || qualityDialog.classList.contains('is-closing')) return;
  const video = this === videoProbe;
  const result = $('#client-probe-result');
  $('#client-probe-target span')?.remove();
  setProbeBusy(this);
  if (video) qualityPair = null;
  result.textContent = t(video ? 'videoProbeWait' : 'qualityWait');
  try {
    const data = await api('/api/diagnostics/client','POST',video ? {...selection,video:true} : selection);
    if (selection !== qualitySelection || !qualityDialog.open || qualityDialog.classList.contains('is-closing')) return;
    if (!cachedState?.users.some(user => user.username === selection.username && user.profile_token === selection.expected_profile)) {
      qualityPair = null;
      result.textContent = t('qualityChanged');
      return;
    }
    if (data.reason === 'busy' || data.status === 'busy') {
      qualityPair = null;
      result.textContent = t('qualityBusy');
      return;
    }
    if (video) return renderVideoProbe(data,result);
    if (!['ok','partial'].includes(data.status) || !data.samples?.length) {
      qualityPair = null;
      result.textContent = t('qualityChanged');
      return;
    }
    result.textContent = t('qualitySample') + ' · ' + data.tested + ' / ' + data.total;
    for (const sample of data.samples) {
      const rows = [['qualityPacket',sample.received + ' / ' + sample.sent]];
      if (sample.received) {
        rows.push(['qualityRtt',qualityMs(sample.latency_ms)],['qualitySpread',qualityMs(sample.jitter_ms)],
          ['qualityLoss',Number.isFinite(sample.loss_pct) ? qualityNumber(sample.loss_pct) + '%' : '—',sample.loss_pct > 0]);
      }
      const large = sample.mtu_sent === 2 && [0,1,2].includes(sample.mtu_received);
      const mtuStatus = large && sample.mtu_received === 1 ? t('flowPartial')
        : sample.mtu_ok === true ? t('testOk') : sample.mtu_ok === false ? t('qualityMtuMiss') : '—';
      const mtu = large ? mtuStatus + ' · ' + sample.mtu_received + ' / 2' : mtuStatus;
      if (sample.flow) rows.unshift(...flowRows(sample));
      rows.push(['MTU',sample.mtu + ' · ' + mtu,sample.mtu_ok === false]);
      result.insertAdjacentHTML('beforeend',qualityTable(rows));
      if (!sample.received) result.insertAdjacentHTML('beforeend','<p class="muted">' + escapeHtml(t('qualityNoReply')) + '</p>');
    }
    if (data.samples.some(sample => sample.flow)) {
      compareFlows(data,result);
      const note = document.createElement('p');
      note.className = 'muted';
      note.textContent = t('flowNote');
      result.append(note);
    } else qualityPair = null;
  } catch {
    if (selection === qualitySelection) {
      qualityPair = null;
      result.textContent = t('probeProblem');
    }
  } finally {
    if (selection === qualitySelection) setProbeBusy(null);
  }
};

async function showQualityHistory() {
  const button = $('#quality-reload');
  const result = $('#quality-hours');
  if (button.disabled) return;
  setBusy(button,true);
  try {
    const {hours} = await api('/api/diagnostics/history');
    result.innerHTML = hours.map(hour => {
      const when = new Date(hour.hour * 1000).toLocaleString(locale(),{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
      const rows = [];
      if (hour.samples) rows.push(['qualitySample',hour.samples],
        ['qualityIssues',[hour.loss,hour.missing,hour.mtu].join(' · '),hour.loss || hour.mtu]);
      if (hour.checks) rows.push(['qualityChecks',hour.checks + ' · ' + hour.dns,hour.dns]);
      if (hour.dtls || hour.tls) rows.push(['DTLS / TLS',hour.dtls + ' / ' + hour.tls]);
      return '<time>' + escapeHtml(when) + '</time>' + qualityTable(rows);
    }).join('') || escapeHtml(t('noLogs'));
  } catch {
    result.textContent = t('probeProblem');
  } finally {
    setBusy(button,false);
  }
}
$('#quality-reload').onclick = showQualityHistory;
$('#quality-history').ontoggle = event => { if (event.target.open) void showQualityHistory(); };

function presenceAssignments(account) {
  if (!Array.isArray(account.tunnels) && (account.tunnel_all || account.tunnel === '*')) {
    return (cachedState?.tunnel_policy?.gateways || []).filter(g => g.eligible ?? g.managed).map(g => g.id);
  }
  return assignedIds(account);
}

function presenceGroups(view) {
  const {mode} = view;
  const report = sampleFresh(view.at) ? view.report : null;
  const gateways = new Map((cachedState?.tunnel_policy?.gateways || []).map(g => [g.id,g]));
  const accounts = new Map((cachedState?.users || []).map(user => [user.username,user]));
  const live = new Map();
  const servers = (report?.servers || []).map(server => {
    const members = [];
    const title = server.kind === 'unknown' ? t('presenceUnknown')
      : server.kind === 'local' ? t('presenceLocal')
      : server.kind === 'tunnel' && gateways.has(server.id) ? gatewayLabel(gateways.get(server.id))
      : server.host || server.name;
    const caption = server.kind === 'node' ? (server.name !== server.host ? server.name : t('presenceNode'))
      : server.kind === 'local' ? server.host : '';
    if (server.available) {
      for (const [username,count] of Object.entries(server.users)) {
        const account = accounts.get(username);
        if (!account || !Number.isInteger(count) || count <= 0) continue;
        members.push({account,count,detail:server.details?.[username]});
        if (server.kind === 'tunnel') live.set(server.id + '/' + username,count);
        live.set(username,(live.get(username) || 0) + count);
      }
    }
    const unlinked = server.available && Number.isInteger(server.unlinked_sessions) && server.unlinked_sessions > 0
      ? server.unlinked_sessions : 0;
    return {id:server.id, kind:server.kind, title, caption, available:server.available, members, unlinked};
  });
  if (mode === 'online') return servers;
  const groups = new Map();
  for (const gateway of cachedState?.tunnel_policy?.gateways || []) {
    groups.set(gateway.id,{id:gateway.id, kind:'tunnel', title:gatewayLabel(gateway), available:true, members:[]});
  }
  groups.set('general',{id:'general', kind:'general', title:t('presenceGeneral'), available:true, members:[]});
  for (const account of accounts.values()) {
    if (mode === 'active' ? customerAccountStatus(account) !== 'active' : !(account.profile_token || account.profile_url)) continue;
    const assigned = presenceAssignments(account);
    const fallback = account.tunnel_all || account.tunnel === '*' ? '@all' : 'general';
    for (const id of assigned.length ? assigned : [fallback]) {
      const title = id === '@all' ? t('accessAll') : (id === account.tunnel && account.tunnel_domain) || id;
      if (!groups.has(id)) groups.set(id,{id,kind:'tunnel',title,available:true,members:[]});
      const key = assigned.length ? id + '/' + account.username : account.username;
      groups.get(id).members.push({account,count:live.get(key) || 0});
    }
  }
  return [...groups.values()];
}

function presenceBytes(item) {
  const bytes = value => Number.isFinite(value) && value >= 0 ? trafficText(value) : '—';
  return ['↓ ' + bytes(item.download),'↑ ' + bytes(item.upload)].join(' · ');
}

function presenceTraffic(users,total) {
  const sum = {download:0,upload:0,measured:0};
  for (const {detail} of users) {
    const sample = detail?.session_traffic;
    if (!sample) continue;
    for (const key of Object.keys(sum)) sum[key] += sample[key];
  }
  if (!sum.measured) return '';
  const coverage = sum.measured < total ? ' · ' + fill('presenceMeasured',{n:sum.measured,total}) : '';
  return '<div class="presence-traffic"><span>' + escapeHtml(t('presenceTraffic') + coverage)
    + '</span><strong>' + escapeHtml(presenceBytes(sum)) + '</strong></div>';
}

function presenceDevices(detail,count) {
  if (!detail?.devices?.length) return '';
  const e = escapeHtml;
  const entries = detail.devices.map((device,i) => {
    const label = [count > 1 && fill('sessionIndex',{n:i + 1}), device.model || device.platform || t('modelNotReported')];
    const extra = [device.model && device.platform,sessionTime(device)].filter(Boolean);
    return `<li><div><strong>${e(label.filter(Boolean).join(' · '))}</strong>${extra.length ? '<small>' + e(extra.join(' · ')) + '</small>' : ''}</div>
      <span>${e(presenceBytes(device))}</span></li>`;
  }).join('');
  const limit = count > detail.devices.length ? '<li>' + e(t('presenceDeviceLimit')) + '</li>' : '';
  return '<ul class="presence-devices">' + entries + limit + '</ul>';
}

function renderPresence(reset = false) {
  const view = presenceView;
  if (!view) return;
  const {mode,failed,gateway} = view;
  const stale = Boolean(view.report && !sampleFresh(view.at));
  const report = stale ? null : view.report;
  const online = mode === 'online';
  const list = $('#presence-list');
  const query = $('#presence-search').value.trim().toLowerCase();
  const note = $('#presence-note');
  const summary = $('#presence-summary');
  const clock = $('#presence-time');
  const e = escapeHtml;
  for (const tab of presenceDialog.querySelectorAll('[data-presence-tab]')) {
    tab.setAttribute('aria-pressed',String(tab.dataset.presenceTab === mode));
  }
  $('#presence-hint').textContent = t(online ? 'presenceHintOnline' : 'presenceHintAssigned');
  note.hidden = !failed && !stale && report?.coverage_complete !== false;
  note.textContent = note.hidden ? '' : t(stale ? 'sampleOld' : failed ? 'presenceError' : 'presencePartial');
  clock.textContent = view.report ? dateText(view.report.server_time,{timeStyle:'medium'}) : '';
  if (!report && (online || !cachedState)) {
    list.replaceChildren();
    view.markup = null;
    summary.textContent = failed || stale ? t('presenceNoData') : t('loading');
    return;
  }
  const expanded = new Set([...list.querySelectorAll('details[open]')].map(el => el.dataset.server));
  const focused = document.activeElement?.closest('#presence-list .presence-group')?.dataset.server;
  const position = reset ? 0 : list.scrollTop;
  const names = new Set();
  let sessions = 0;
  let available = false;
  const groups = presenceGroups(view);
  const hosts = new Map((cachedState?.tunnel_policy?.gateways || []).map(g => [g.id,gatewayLabel(g)]));
  const order = new Intl.Collator(locale(),{numeric:true,sensitivity:'base'});
  if (gateway) groups.sort((a,b) => Number(b.id === gateway) - Number(a.id === gateway));
  const start = reset || !list.querySelector('.presence-group');
  const rows = [];
  for (const group of groups) {
    available ||= group.available;
    const full = !query || [group.title,group.caption].some(text => text?.toLowerCase().includes(query));
    const users = group.members.filter(({account}) => full || account.username.toLowerCase().includes(query));
    if (query && !full && !users.length) continue;
    users.sort((a,b) => order.compare(a.account.username,b.account.username));
    const total = users.reduce((sum,row) => sum + row.count,0);
    sessions += total;
    const open = query || (start ? gateway ? gateway === group.id : users.length > 0 && users.length <= 20 : expanded.has(group.id));
    const count = group.available ? users.length : '—';
    const details = [group.caption, !group.available ? t('presenceNoData')
      : online ? fill('sessionsCount',{count:total}) : ''].filter(Boolean).join(' · ');
    const blockedCount = users.reduce((n, item) => n + (customerAccountStatus(item.account) === 'active' ? 0 : item.count),0);
    const alert = [group.unlinked && full && fill('unmatchedCount',{count:group.unlinked}),
      blockedCount && fill('closingWarning',{count:blockedCount})].filter(Boolean).join(' · ');
    const members = users.map(({account,count,detail}) => {
      const name = account.username;
      names.add(name);
      const assigned = online ? presenceAssignments(account) : [];
      const mismatch = assigned.length && !assigned.includes(group.id)
        ? `<small>${e(t('presenceSelected'))} · ${e(assigned.map(id => hosts.get(id) || id).join(', '))}</small>` : '';
      const state = customerAccountStatus(account);
      const live = state !== 'active' ? state : count ? 'true' : report?.coverage_complete ? 'false' : 'unknown';
      const status = state !== 'active' ? t(state) + (count ? ' · ' + fill('closingWarning',{count}) : '')
        : count ? fill('sessionsCount',{count}) : live === 'false' ? t('offline') : '—';
      const info = qualityDetails(detail);
      const at = view.transports?.get(group.id + '/' + name)?.at;
      const change = online && at ? '<small class="check">' + e(t('qualityChanges')) + ' · ' + e(new Date(at).toLocaleTimeString(locale())) + '</small>' : '';
      const button = online && state === 'active' && account.profile_token && ['local','tunnel'].includes(group.kind)
        ? '<button type="button" class="button ghost quality-open" data-probe-user="' + e(name) + '" aria-label="' + e(t('qualityOpen') + ' · ' + name) + '">' + e(t('qualityOpen')) + '</button>' : '';
      const devices = online && group.kind === 'tunnel' ? presenceDevices(detail,count) : '';
      return `<div class="presence-user" data-username="${e(name)}" data-live="${live}"><b>${e(name)}${mismatch}${info ? '<small>' + e(info) + '</small>' : ''}${change}</b><span>${e(status)}</span>${button}${devices}</div>`;
    }).join('');
    const empty = !group.available ? 'presenceNoData' : online ? 'presenceNoOnline' : 'presenceEmpty';
    rows.push(`<details class="presence-group" data-server="${e(group.id)}" ${open ? 'open' : ''}>
      <summary>${customerActionIcon('tunnel')}<b>${e(group.title)}${details ? `<small>${e(details)}</small>` : ''}${alert ? `<small class="access-warning">${e(alert)}</small>` : ''}</b>
      <span class="presence-count${online && users.length && !alert ? ' live' : ''}">${count}</span></summary>
      ${online && group.kind === 'tunnel' ? presenceTraffic(users,total) : ''}
      ${members || `<p class="presence-empty">${e(t(empty))}</p>`}
    </details>`);
  }
  const prefix = online && !report.coverage_complete ? '≥ ' : '';
  const count = prefix + names.size;
  summary.textContent = online && !available ? t('presenceNoData') : fill('tunnelCount',{count})
    + (online ? ' · ' + fill('sessionsCount',{count:prefix + sessions}) : '');
  const markup = rows.join('') || `<p class="presence-empty">${e(t('noMatchingCustomers'))}</p>`;
  if (reset || markup !== view.markup) {
    list.innerHTML = markup;
    view.markup = markup;
    if (focused) [...list.querySelectorAll('details')].find(el => el.dataset.server === focused)
      ?.querySelector('summary').focus({preventScroll:true});
  }
  list.scrollTop = position;
}

async function refreshPresence() {
  const view = presenceView;
  if (!view || view.loading || document.hidden || qualityDialog.open) return;
  view.loading = true;
  setBusy($('#presence-refresh'),true);
  try {
    let report, started;
    // A rename, reassignment or reused username can race two read-only requests.
    for (let attempt = 0; attempt < 2; attempt++) {
      if (!cachedState) await load();
      if (view !== presenceView) return;
      started = Date.now();
      const [synced, sample] = await Promise.all([syncCustomers({force:true}), api('/api/server-presence')]);
      if (view !== presenceView) return;
      if (synced && sample.revision && sample.revision === cachedState?.tunnel_policy?.revision && Array.isArray(sample.servers)) {
        report = sample;
        break;
      }
    }
    if (report?.server_time < view.report?.server_time) throw new Error('Older presence sample');
    trackTransports(view,report);
    if (!report || !view.report || view.report.server_time !== report.server_time) {
      view.at = report ? started : 0;
    }
    view.report = report;
    armStaleTimer();
    view.failed = !report;
  } catch {
    view.transports = null;
    view.report = null;
    view.failed = true;
  } finally {
    if (view === presenceView) {
      view.loading = false;
      setBusy($('#presence-refresh'),false);
      renderPresence();
    }
  }
}

function openPresence(mode,gateway = '') {
  if (presenceDialog.open) return;
  presenceView = {mode,gateway,report:null};
  $('#presence-search').value = '';
  renderPresence(true);
  presenceDialog.showModal();
  void refreshPresence();
}
for (const button of document.querySelectorAll('[data-presence]')) button.onclick = () => openPresence(button.dataset.presence);
for (const button of presenceDialog.querySelectorAll('[data-presence-tab]')) {
  button.onclick = () => {
    presenceView.mode = button.dataset.presenceTab;
    renderPresence(true);
  };
}
$('#presence-search').oninput = () => renderPresence(true);
$('#presence-refresh').onclick = refreshPresence;
$('#presence-close').onclick = () => closeModal(presenceDialog);
presenceDialog.addEventListener('close', () => {
  presenceView = null;
  $('#presence-list').replaceChildren();
  $('#presence-search').value = '';
  // The dialog takes over the customer timer while open. Refresh the cards on return.
  if (expiryDueOnReturn) onCustomerExpiry();
  else if (customerRefreshSeconds) void refreshTelemetry();
});

function openDeviceLogin98(account) {
  const dialog = $('#device-login-dialog');
  if (dialog.open) return;
  const {username, profile_token:expected_profile} = account;
  const pilot = username === 'Userrtm';
  const heading = $('#device-login-title');
  heading.dataset.i18n = pilot ? 'deviceCertificates' : 'deviceTitle98';
  heading.textContent = t(heading.dataset.i18n);
  const form = dialog.querySelector('form');
  const panel = $('#device-login-panel');
  const error = $('#device-login-error');
  const cancel = $('#device-login-close');
  const signal = new AbortController();
  const path = '/api/users/' + encodeURIComponent(username) + '/device-login';
  let busy = false;
  let poll, polling = false, pollsLeft = 18;
  const active = () => !signal.signal.aborted && dialog.open && !dialog.classList.contains('is-closing');
  const send = (action, fields = {}) => api(path,'POST',{action, expected_profile, ...fields},{signal:signal.signal});
  async function manualActivation({targets, index}, name) {
    const started = performance.now();
    const {name:target, sessions, proof, sampled, remote} = await send('preview',{targets,index});
    if (!active()) return null;
    if (target !== name || !Number.isSafeInteger(sessions) || sessions < 0 || sessions > 1000000 ||
        typeof proof !== 'string' || !/^[a-f0-9]{64}$/.test(proof) ||
        !Number.isSafeInteger(sampled) || sampled <= 0 || typeof remote !== 'boolean') throw new Error();
    const interrupt = sessions > 0;
    const summary = [name,fill('deviceCount100',{n:sessions}),t(pilot ? 'deviceRestart14' : 'deviceRestart100'),
                     remote && t('deviceRemote100'),t(remote ? 'deviceCheckTime100' : 'deviceLocalReview106')].filter(Boolean).join('\n\n');
    if (!await askAction({title:'deviceNow100', message:summary,
                          approveLabel:interrupt ? 'deviceReview100' : 'deviceNow100'}) || !active()) return null;
    if (interrupt && (!await askAction({
      title:'deviceWarn100', message:name + '\n\n' + fill('deviceImpact100',{n:sessions}),
      approveLabel:fill('deviceInterrupt100',{n:sessions}), danger:true
    }) || !active())) return null;
    // The server also checks the signed sample, its age and the exact live sessions.
    if (performance.now() - started >= 60000) throw new Error();
    pollsLeft = 18;
    return send('now',{targets,index,sessions,proof,sampled,interrupt});
  }
  function show(data) {
    panel.replaceChildren();
    polling = false;
    function line(parent, text, tag = 'p') {
      const row = document.createElement(tag);
      row.textContent = text;
      parent.append(row);
      return row;
    }
    function button(parent, label, action, fields = {}, approval, targetName) {
      const item = line(parent,t(label),'button');
      item.className = 'button ' + (action === 'revoke' ? 'ghost danger' :
                                    action === 'allow' || (action === 'schedule' && !data.ready) ? 'primary' : 'ghost');
      item.type = 'button';
      item.onclick = () => update(action,fields,approval,targetName);
      if (targetName) item.setAttribute('aria-label',t(label) + ' · ' + targetName);
    }
    const subscription = data.subscription === true;
    if (pilot || subscription) {
      // The session limit is independent of the number of registered certificates.
      line(panel,username,'strong');
      line(panel,t('deviceRegistered14') + ' · ' + data.devices.length,'strong');
      const direct = data.direct === true;
      if (direct || data.self_service === true) {
        line(panel,t('deviceConcurrent14') + ' · ' + data.limit,'strong');
        if (direct) line(panel,t('deviceDirect15'));
        else if (data.ready) line(panel,t('deviceSelfService14')).className = 'muted';
      }
    } else {
      line(panel, username + ' · ' + data.devices.length + ' / ' + data.limit, 'strong');
    }
    for (const device of data.devices) {
      const row = line(panel,'','div');
      row.className = 'cert-device-row';
      const cell = line(row,'','div');
      // Show the same short reference in both dialogs to distinguish identical phone names.
      const issuer = data.issuer_refs?.[device.id];
      const hint = typeof issuer === 'string' && /^[A-Za-z0-9_-]{8}$/.test(issuer) ? ' · CA …' + issuer : '';
      const name = pilot && typeof device.id === 'string' ? device.label + ' · #' + device.id.slice(-8) + hint : device.label;
      line(cell,name,'strong');
      line(cell,t('deviceUntil98') + ' ' + dateText(device.expires_at),'small');
      if (!pilot) {
        button(row, 'deviceRevoke98', 'revoke', {device_id:device.id},
               {title:'deviceRevoke98',message:t('deviceRevInfo98'),danger:true});
      }
    }
    if (!pilot && data.devices.length) line(panel,t('deviceRevInfo98')).className = 'muted';
    const plan = data.activation;
    if (plan?.failed === true) line(panel,t('deviceFailed99')).className = 'modal-error';
    if (plan && typeof plan.targets === 'string' && /^[a-f0-9]{64}$/.test(plan.targets) &&
        Array.isArray(plan.names) && plan.names.length && plan.names.every(name => typeof name === 'string' && name.trim()) &&
        Number.isInteger(plan.ready) && plan.ready >= 0 && plan.ready <= plan.names.length) {
      line(panel,t('deviceReady99') + ' · ' + plan.ready + ' / ' + plan.names.length,'strong');
      // Enrollment is authorized independently of the remaining gateway activations.
      const remaining = plan.ready < plan.names.length;
      if (remaining && plan.ready > 0 && data.ready) line(panel,t('devicePartial101')).className = 'muted';
      const states = new Map([['ready','deviceOnline99'],['pending','deviceOff99'],
                              ['upgrade','deviceUpgrade99'],['failed','deviceError99'],['unavailable','deviceCheck99']]);
      const manual = Array.isArray(plan.manual) && plan.manual.length === plan.names.length &&
                     plan.manual.every(v=>typeof v === 'boolean');
      const scoped = pilot && plan.scheduled && Number.isInteger(plan.idle_index) &&
                     plan.idle_index >= 0 && plan.idle_index < plan.names.length;
      const running = Number.isInteger(plan.running) && plan.running >= 0 && plan.running < plan.names.length;
      if (Array.isArray(plan.states) && plan.states.length === plan.names.length && plan.states.every(v=>states.has(v))) {
        const list = line(panel,'','div');
        if (manual) list.className = 'device-targets';
        plan.names.forEach((name,i) => {
          const row = line(list,'','div');
          const label = manual ? line(row,'','div') : row;
          line(label,name,'strong');
          const waiting = scoped && i === plan.idle_index && plan.states[i] === 'pending';
          const status = waiting ? 'oneWait105' : i === plan.running ? 'deviceRunning100' : states.get(plan.states[i]);
          line(label,(manual ? '' : ' · ') + t(status),'span').className = 'muted';
          const idlePin = plan.idle_pins?.[i];
          if (pilot && !plan.scheduled && !plan.other_request && !running && plan.states[i] === 'pending' &&
              typeof idlePin === 'string' && /^[a-f0-9]{64}$/.test(idlePin)) {
            button(label,'oneIdle105','schedule',{targets:idlePin,index:i},{
              title:'oneIdle105', approveLabel:'oneIdle105',
              message:username + '\n' + name + '\n\n' + t('oneConfirm105')
            },name);
          }
          if (remaining && plan.states[i] === 'pending' && manual && plan.manual[i] && !running && !plan.other_request) {
            button(row,'deviceNow100','preview',{targets:plan.targets,index:i},null,name);
          }
        });
      } else line(panel,plan.names.join(' · ')).className = 'muted';
      polling = running || Boolean(scoped && !plan.failed);
      if (plan.other_request === true && remaining) line(panel,t('deviceOther99')).className = 'muted';
      const pending = plan.scheduled === true;
      if (pending || (remaining && plan.scheduled === false && plan.eligible === true && !plan.other_request && !running)) {
        const label = pending ? 'deviceUnschedule99' : 'deviceSchedule99';
        const hint = scoped ? plan.names[plan.idle_index] + ' · ' + dateText(plan.until,
          {day:'numeric', month:'short', hour:'2-digit', minute:'2-digit'}) :
          plan.single ? t('deviceRequested100') : pending ? t('deviceUntil99') + ' ' + dateText(plan.until,
          {day:'numeric', month:'short', hour:'2-digit', minute:'2-digit'}) : t('deviceWindow99');
        line(panel,hint).className = 'muted';
        const names = scoped ? plan.names[plan.idle_index] : plan.single && running ? plan.names[plan.running] :
          plan.names.map((name,i) => (i + 1) + '. ' + name).join('\n');
        button(panel,label,pending ? 'unschedule' : 'schedule',{targets:plan.targets}, {
          title:label, approveLabel:label,
          message:username + '\n' + names + '\n\n' + t(pending ? 'deviceStop99' : pilot ? 'deviceConfirm14' : 'deviceConfirm99')
        });
      }
    }
    if (pilot && typeof data.pilot_control === 'string' && /^[0-9a-f]{64}$/.test(data.pilot_control)) {
      const enabled = data.self_service === true;
      const label = enabled ? 'pilotOff' : 'pilotOn';
      const notice = (enabled ? '' : t('pilotConfirm') + '\n\n') + t('pilotKeep');
      button(panel,label,enabled ? 'pilot_off' : 'pilot_on',{targets:data.pilot_control},
             {title:label,approveLabel:label,message:username + '\n\n' + notice});
    }
    if (pilot && data.idle_nodes && /^[0-9a-f]{64}$/.test(data.idle_nodes.targets)) {
      const enabled = data.idle_nodes.enabled === true;
      const label = enabled ? 'autoNodesDisable' : 'autoNodesEnable';
      const prompt = t(enabled ? 'autoNodesStopInfo' : 'autoNodesInfo');
      line(panel,t('autoNodesInfo')).className = 'muted';
      button(panel,label,enabled ? 'autonodes_off' : 'autonodes_on',
             {targets:data.idle_nodes.targets}, {title:label,approveLabel:label,message:username + '\n' + prompt});
    }
    if (!data.ready) line(panel,t('deviceWait98')).className = 'muted';
    if (!pilot && !subscription && data.until) {
      line(panel,t('deviceAllowed98') + ' ' + dateText(data.until, {hour:'2-digit', minute:'2-digit'}));
      button(panel,'deviceCancel98','cancel');
    } else if (!pilot && !subscription && data.ready && data.devices.length < data.limit) {
      line(panel,t('deviceHow98')).className = 'muted';
      button(panel,'deviceAllow98','allow');
    }
    button(panel,pilot ? 'deviceReload13' : 'refresh','list');
  }
  async function update(action, fields = {}, approval, targetName) {
    if (busy || !active()) return;
    clearTimeout(poll);
    busy = true;
    error.hidden = true;
    form.setAttribute('aria-busy','true');
    for (const el of panel.querySelectorAll('button')) el.disabled = true;
    try {
      if (approval && !await askAction(approval)) return;
      if (!active()) return;
      if (pilot && !currentHistoryAccount({username, profile_token:expected_profile})) {
        throw Object.assign(new Error(),{code:'customer_changed'});
      }
      const result = action === 'preview' ? await manualActivation(fields,targetName) : await send(action,fields);
      if (active() && result !== null) {
        if (pilot && !currentHistoryAccount({username, profile_token:expected_profile})) {
          throw Object.assign(new Error(),{code:'customer_changed'});
        }
        show(result);
      }
    } catch (e) {
      if (!signal.signal.aborted) {
        polling = false;
        error.textContent = e.code === 'customer_changed' ? t('deleteRefresh') :
          action === 'preview' && localPreviewCodes.has(e.code) ? t(e.code) :
          t(action === 'preview' ? 'deviceRetry100' : 'deviceReadFailed98');
        error.hidden = false;
      }
    } finally {
      if (!signal.signal.aborted) {
        busy = false;
        form.removeAttribute('aria-busy');
        for (const el of panel.querySelectorAll('button')) el.disabled = false;
        // Only poll the read-only list. A cancelled review resumes pending status checks.
        if (polling && pollsLeft > 0 && active()) {
          poll = setTimeout(()=>{ pollsLeft--; void update('list'); },5000);
        }
      }
    }
  }
  error.hidden = true;
  panel.textContent = username;
  cancel.onclick = () => closeModal(dialog);
  dialog.addEventListener('close', () => {
    clearTimeout(poll);
    signal.abort();
    cancel.onclick = null;
    panel.replaceChildren();
    form.removeAttribute('aria-busy');
  }, {once:true});
  dialog.showModal();
  void update('list');
}

function openCustomerNote(account) {
  const dialog = $('#customer-note-dialog'), form = $('#customer-note-form');
  const input = $('#customer-note-input'), error = $('#customer-note-error');
  const submit = form.querySelector('[type=submit]'), cancel = $('#customer-note-cancel');
  if (dialog.open || form.onsubmit) return;
  const {username, profile_token:expected_profile} = account;
  $('#customer-note-name').textContent = username;
  input.value = account.note || '';
  error.hidden = true;
  cancel.onclick = () => closeModal(dialog);
  form.onsubmit = async event => {
    event.preventDefault();
    if (submit.disabled || dialog.classList.contains('is-closing')) return;
    const note = input.value.trim();
    if ([...note].length > 300) {
      error.textContent = t('noteHelp');
      error.hidden = false;
      input.focus();
      return;
    }
    error.hidden = true;
    setBusy(submit, true);
    cancel.disabled = input.disabled = true;
    try {
      await api('/api/users/' + encodeURIComponent(username) + '/note','POST',{expected_profile,note});
      // A pending snapshot may predate this edit. Wait before fetching the saved note.
      if (customerSyncRequest) await customerSyncRequest;
      const refreshed = await syncCustomers({force:true, reportError:true});
      await closeModal(dialog);
      if (refreshed) toast(t('noteSaved'));
    } catch (problem) {
      error.textContent = problem.message;
      error.hidden = false;
    } finally {
      cancel.disabled = input.disabled = false;
      setBusy(submit, false);
    }
  };
  dialog.addEventListener('close', () => {
    form.onsubmit = null;
    input.value = '';
    $('#customer-note-name').textContent = error.textContent = '';
    cancel.onclick = null;
  },{once:true});
  dialog.showModal();
}

function askAction({ title, message, confirmLabel = 'save', approveLabel = 'approveAction', danger = false, field, copy, review }) {
  const dialog = $('#action-dialog');
  const form = $('#action-form');
  if (dialog.open || form.onsubmit) return Promise.resolve(null);
  const input = $('#action-input');
  const copyBox = $('#action-copy');
  const submit = $('#submit-action');
  const cancel = $('#cancel-action');
  const isLimit = field?.type === 'number';
  const isCopy = copy !== undefined;

  $('#action-title').textContent = t(title);
  $('#action-message').textContent = message || '';
  $('#action-message').hidden = !message;
  if (review) {
    review.hidden = false;
    dialog.setAttribute('aria-describedby', 'action-message ' + review.id);
  }
  submit.textContent = t(field || isCopy ? confirmLabel : approveLabel);
  submit.classList.toggle('danger', danger);
  submit.classList.toggle('primary', !danger);
  cancel.hidden = isCopy;
  input.hidden = input.disabled = !field;
  input.required = Boolean(field);
  input.type = field?.type || 'text';
  input.autocomplete = field?.type === 'password' ? 'new-password' : 'off';
  input.autocapitalize = 'none';
  input.inputMode = isLimit ? 'numeric' : 'text';
  input.min = isLimit ? '1' : '';
  input.max = isLimit ? '10' : '';
  input.maxLength = title === 'gatewayRename' ? 253 : 128;
  input.value = field?.value || '';
  input.oninput = isLimit ? () => {
    submit.textContent = t(input.valueAsNumber < Number(field.value) ? 'limitReview' : confirmLabel);
  } : null;
  copyBox.hidden = !isCopy;
  copyBox.value = copy ?? '';

  return new Promise(resolve => {
    let result = null;
    form.onsubmit = (event) => {
      event.preventDefault();
      if (dialog.classList.contains('is-closing')) return;
      result = field ? input.value : true;
      void closeModal(dialog);
    };
    dialog.addEventListener('close', () => {
      if (review) {
        review.hidden = true;
        dialog.setAttribute('aria-describedby', 'action-message');
      }
      input.value = copyBox.value = '';
      input.oninput = null;
      form.onsubmit = null;
      resolve(result);
    }, { once:true });
    dialog.showModal();
    dialog.scrollTop = 0;
    if (isCopy) copyBox.select();
  });
}

$('#cancel-action').onclick = () => closeModal($('#action-dialog'));

let qrProfileUrl = '';
let qrProfileUser = '';
function openProfileQr(user, url) {
  const dialog = $('#profile-qr-dialog');
  if (dialog.open || !url) return;
  try {
    const parsed = new URL(url);
    if (!['https:','http:'].includes(parsed.protocol)) throw new Error(t('qrFailed'));
    const qr = panelQr(0, 'M');
    qr.addData(parsed.href); qr.make();
    const canvas = $('#profile-qr-canvas');
    const count = qr.getModuleCount(), cell = 8, quiet = 4;
    canvas.width = canvas.height = (count + quiet * 2) * cell;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#000';
    for (let row = 0; row < count; row++) for (let col = 0; col < count; col++) {
      if (qr.isDark(row,col)) ctx.fillRect((col + quiet) * cell,(row + quiet) * cell,cell,cell);
    }
    qrProfileUrl = url; qrProfileUser = user;
    $('#profile-qr-title').textContent = fill('qrTitle', { user });
    $('#profile-qr-link').value = url;
    $('#share-profile-qr').hidden = typeof navigator.share !== 'function';
    dialog.showModal();
  } catch { toast(t('qrFailed'), true); }
}
$('#profile-qr-dialog').addEventListener('close', () => {
  qrProfileUrl = qrProfileUser = '';
  $('#profile-qr-link').value = '';
  const canvas = $('#profile-qr-canvas');
  canvas.getContext('2d').clearRect(0,0,canvas.width,canvas.height);
});
$('#copy-profile-qr').onclick = async () => {
  try {
    // The fallback must be inside the modal to remain focusable.
    const input = $('#profile-qr-link');
    try { await navigator.clipboard.writeText(qrProfileUrl); }
    catch { input.select(); if (!document.execCommand('copy')) throw new Error(t('clipboardUnavailable')); }
    toast(t('personalSetupCopied'));
  } catch { $('#profile-qr-link').select(); }
};
$('#save-profile-qr').onclick = () => {
  const anchor = document.createElement('a');
  anchor.download = 'UserrTM-' + qrProfileUser.replace(/[^A-Za-z0-9_-]/g,'_') + '-QR.png';
  anchor.href = $('#profile-qr-canvas').toDataURL('image/png'); anchor.click();
};
$('#share-profile-qr').onclick = async () => {
  try {
    const dataUrl = $('#profile-qr-canvas').toDataURL('image/png');
    const bytes = Uint8Array.from(atob(dataUrl.split(',')[1]), c => c.charCodeAt(0));
    const file = new File([bytes], 'UserrTM-QR.png', { type:'image/png' });
    if (navigator.canShare?.({ files:[file] })) await navigator.share({ files:[file], title:'UserrTM Servers' });
    else await navigator.share({ url:qrProfileUrl, title:'UserrTM Servers' });
  } catch (error) { if (error.name !== 'AbortError') toast(error.message, true); }
};
for (const id of ['profile-qr-dialog','client-history-dialog']) {
  $(`#${id} form`).onsubmit = event => { event.preventDefault(); void closeModal($(`#${id}`)); };
}
// Only show a gateway observed on this live session. A customer's assigned
// tunnel, setup browser or remembered model cannot establish a connection.
function deviceServer(server) {
  const host = server?.host || '';
  const label = server?.kind === 'local' ? t('presenceLocal')
    : server?.kind === 'node' ? server.name || t('presenceNode')
    : server?.kind === 'tunnel' ? t('sessionGateway') : '';
  return label ? [label, host !== label && host].filter(Boolean).join(' · ') : t('presenceUnknown');
}
function sessionTime(device) {
  const transport = String(device.transport || '').toUpperCase();
  const start = device.connected_at > 0 && dateText(device.connected_at, {dateStyle:'short', timeStyle:'medium'});
  return [transport === 'DTLS' || transport === 'TLS' ? transport : '', start].filter(Boolean).join(' · ');
}
let clientHistoryUser = null;
function currentHistoryAccount(user) {
  return cachedState?.users?.some(item => item.username === user.username && item.profile_token === user.profile_token);
}
// An older dashboard document may be open while the updated script loads.
const historyCertificates = $('#client-certificates');
historyCertificates?.addEventListener('click', () => {
  const account = clientHistoryUser;
  const dialog = $('#client-history-dialog');
  if (!dialog.open || dialog.classList.contains('is-closing') || account?.username !== 'Userrtm') return;
  if (!account.profile_token || !currentHistoryAccount(account)) return renderClientHistory(account);
  openDeviceLogin98(account);
});
$('#client-history-dialog').addEventListener('close', () => {
  clientHistoryUser = null;
  if (historyCertificates) historyCertificates.hidden = historyCertificates.disabled = true;
  $('#client-history-list').replaceChildren();
});
function renderClientHistory(user) {
  const box = $('#client-history-list');
  const sameAccount = currentHistoryAccount(user);
  if (historyCertificates) {
    historyCertificates.hidden = user.username !== 'Userrtm';
    historyCertificates.disabled = historyCertificates.hidden || !sameAccount || !user.profile_token;
  }
  if (!sameAccount) {
    box.textContent = t('deleteRefresh');
    return;
  }
  const data = telemetryFor(user);
  const created = Number(user.created_at) || 0;
  let records = (data?.device_history || []).filter(device => Number(device.last_seen) >= created);
  if (!records.length && data?.last_device && (data.last_device.model || data.last_device.platform || data.last_device.agent)) {
    const stamp = Math.max(data.connected_at || 0,data.disconnected_at || 0);
    if (stamp >= created && stamp) records = [{...data.last_device, first_seen:0, last_seen:stamp}];
  }
  const stamp = value => value ? dateText(value,{dateStyle:'medium',timeStyle:'short'}) : t('unknown');
  const { details:reported, suggestSetup } = reportedDevices(data,user);
  const hint = suggestSetup ? `<p class="muted">${escapeHtml(t('openConnectModelHint'))}</p>` : '';
  const live = reported.filter(item => item.live && liveTelemetry());
  const extra = reported.filter(item => !item.live && liveTelemetry() && data?.sessions);
  const unknown = !liveTelemetry() || connectionFor(user) === 'unknown';
  const current = `<strong class="client-section-title">${escapeHtml(t('liveDevices'))}</strong>` +
    (live.length ? live.map(({title, rest, live:device}) => {
      const info = [rest, sessionTime(device)].filter(Boolean).join(' · ');
      return `<article class="client-history-row client-live"><strong>${escapeHtml(title)}</strong>
        <span class="device-endpoint">${escapeHtml(deviceServer(device.server))}</span>
        <small>${escapeHtml(info)}</small></article>`;
    }).join('') : `<p class="muted">${escapeHtml(t(unknown ? 'telemetryUnavailable' : data?.sessions ? 'modelNotReported' : 'noLiveDevices'))}</p>`) +
    (telemetry?.coverage_complete === false ? `<p class="muted">${escapeHtml(t('presencePartial'))}</p>` : '');
  const notes = extra.length ? `<strong class="client-section-title">${escapeHtml(t('currentDevices'))}</strong>` +
    extra.map(item => `<article class="client-history-row"><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.rest)}</small></article>`).join('') : '';
  const history = records.length ? records.map(device => {
    const model = device.model || t('modelNotReported');
    const client = [device.platform,device.agent].filter(Boolean).join(' · ');
    const first = Number(device.first_seen) >= created ? device.first_seen : 0;
    return `<article class="client-history-row"><strong>${escapeHtml(model)}</strong><small>${escapeHtml(client)}</small><span>${escapeHtml(t('firstSeen'))}: ${escapeHtml(stamp(first))}</span><span>${escapeHtml(t('lastSeen'))}: ${escapeHtml(stamp(device.last_seen))}</span></article>`;
  }).join('') : `<p class="muted">${escapeHtml(t('noClientHistory'))}</p>`;
  box.innerHTML = current + notes + hint + `<strong class="client-section-title">${escapeHtml(t('historyDevices'))}</strong>` + history;
}
async function openClientHistory(username) {
  const user = cachedState?.users?.find(item => item.username === username);
  const dialog = $('#client-history-dialog');
  if (!user || dialog.open) return;
  clientHistoryUser = {...user};
  $('#client-history-title').textContent = fill('clientHistoryTitle',{ user:username });
  renderClientHistory(user); dialog.showModal();
  await refreshTelemetry();
}
// A reduction is a two-step operation. Keep opaque server-issued identifiers
// in this dialog only, and never carry a choice across a refreshed snapshot.
const limitDialog = $('#limit-dialog');
let limitReview = null;

function clearLimitPreview(message = '', retry = false) {
  const view = limitReview;
  clearTimeout(view.timer);
  view.snapshot = null;
  $('#limit-sessions').replaceChildren();
  $('#limit-count').textContent = '';
  $('#limit-hint').textContent = '';
  $('#limit-error').hidden = !message;
  $('#limit-error').textContent = message;
  $('#limit-refresh').hidden = !retry;
  const save = $('#limit-save');
  save.disabled = true;
  save.hidden = Boolean(message);
  save.classList.remove('danger','is-loading');
  save.classList.add('primary');
  save.textContent = t('save');
}
function selectedLimitSessions(snapshot) {
  return [...$('#limit-sessions').querySelectorAll('input:checked')].map(input => snapshot.sessions[Number(input.value)].id);
}
function paintLimitSelection() {
  const snap = limitReview?.snapshot;
  if (!snap || limitReview.saving) return;
  const chosen = selectedLimitSessions(snap).length;
  $('#limit-count').textContent = snap.required ? fill('limitCount', {chosen, required:snap.required}) : '';
  $('#limit-save').disabled = chosen !== snap.required;
  for (const input of $('#limit-sessions').querySelectorAll('input')) {
    input.disabled = !input.checked && chosen >= snap.required;
  }
}
function limitSessionRow(item, index, selectable) {
  const server = deviceServer({kind:item.kind, name:item.server, host:item.host});
  const details = [fill('sessionIndex', {n:index+1}), item.platform, item.agent, sessionTime(item)].filter(Boolean);
  const label = `<span class="limit-choice-details"><strong>${escapeHtml(item.model || t('modelNotReported'))}</strong>
    <span class="device-endpoint">${escapeHtml(server)}</span><small>${escapeHtml(details.join(' · '))}</small></span>`;
  return selectable ? `<label class="limit-choice"><input type="checkbox" value="${index}">${label}</label>`
    : `<div class="limit-choice">${label}</div>`;
}
function limitAccountMatches(view) {
  return cachedState?.users.some(item => item.username === view.user && item.profile_token === view.change.expected_profile
    && Number(item.max_same_clients || 1) === view.change.expected_limit);
}
async function previewLimit() {
  const view = limitReview;
  if (!view || view.loading || view.saving) return;
  clearLimitPreview();
  if (!limitAccountMatches(view)) return clearLimitPreview(t('deleteRefresh'));
  view.loading = true;
  $('#limit-hint').textContent = t('limitReviewLoading');
  try {
    const snap = await api(`${view.path}/limit/preview`, 'POST', view.change);
    if (limitReview !== view || !limitDialog.open) return;
    if (!limitAccountMatches(view)) return clearLimitPreview(t('deleteRefresh'));
    const token = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
    if (!token(snap.revision) || !Array.isArray(snap.sessions) || !snap.sessions.every(item => token(item?.id))
        || new Set(snap.sessions.map(item => item.id)).size !== snap.sessions.length
        || snap.required !== Math.max(0, snap.sessions.length - view.change.max_same_clients)
        || !Number.isFinite(snap.expires_at)) return clearLimitPreview(t('limit_unavailable'), true);
    const remaining = snap.expires_at * 1000 - Date.now() - serverOffset * 1000;
    if (remaining <= 0) return clearLimitPreview(t('limitExpired'), true);
    view.snapshot = snap;
    view.timer = setTimeout(() => {
      if (limitReview === view && !view.saving && view.snapshot === snap) clearLimitPreview(t('limitExpired'), true);
    }, remaining);
    $('#limit-sessions').innerHTML = snap.sessions.map((session, i) => limitSessionRow(session, i, snap.required > 0)).join('');
    $('#limit-hint').textContent = t(snap.required ? 'limitChoose' : 'limitNoDisconnect');
    const save = $('#limit-save');
    save.classList.toggle('danger', snap.required > 0);
    save.classList.toggle('primary', !snap.required);
    save.textContent = t(snap.required ? 'limitDisconnect' : 'save');
    paintLimitSelection();
  } catch (error) {
    if (limitReview === view) clearLimitPreview(error.code ? error.message : t('limit_unavailable'), error.code !== 'customer_changed');
  } finally { view.loading = false; }
}
function openLimitReview(user, path, change) {
  if (limitReview || limitDialog.open) return;
  limitReview = {user, path, change};
  $('#limit-title').textContent = fill('limitAccount', {user});
  $('#limit-change').textContent = t('device' + change.expected_limit) + ' → ' + t('device' + change.max_same_clients);
  $('#limit-cancel').disabled = false;
  limitDialog.showModal();
  void previewLimit();
}
$('#limit-cancel').onclick = () => closeModal(limitDialog);
$('#limit-refresh').onclick = previewLimit;
$('#limit-sessions').onchange = paintLimitSelection;
limitDialog.addEventListener('close', () => {
  if (limitReview) clearLimitPreview();
  limitReview = null;
  $('#limit-title').textContent = '';
});
$('#limit-form').onsubmit = async event => {
  event.preventDefault();
  const view = limitReview;
  const snap = view?.snapshot;
  if (!snap || view.saving || limitDialog.classList.contains('is-closing')) return;
  if (!limitAccountMatches(view)) return clearLimitPreview(t('deleteRefresh'));
  if (snap.expires_at <= Date.now()/1000 + serverOffset) return clearLimitPreview(t('limitExpired'), true);
  const disconnect = selectedLimitSessions(snap);
  if (disconnect.length !== snap.required) return;
  view.saving = true;
  clearTimeout(view.timer);
  setBusy($('#limit-save'), true);
  $('#limit-cancel').disabled = true;
  for (const input of $('#limit-sessions').querySelectorAll('input')) input.disabled = true;
  try {
    const result = await api(`${view.path}/limit/apply`, 'POST', {...view.change, revision:snap.revision, disconnect});
    const counts = [result.disconnected, result.queued, result.unavailable];
    if (result.max_same_clients !== view.change.max_same_clients
        || !counts.every(value => Number.isInteger(value) && value >= 0)
        || counts.reduce((total, value) => total + value, 0) !== snap.required) throw new Error(t('limitCheckResult'));
    const messages = [t('limitUpdated')];
    for (const [field, label] of [['disconnected','limitClosed'],['queued','limitQueued'],['unavailable','limitUnconfirmed']]) {
      if (result[field]) messages.push(t(label) + ' ' + result[field]);
    }
    await closeModal(limitDialog);
    toast(messages.join(' · '), Boolean(result.unavailable));
    await load();
  } catch (error) {
    // A lost response might mean the write succeeded. Don't replay it.
    if (limitReview === view) {
      clearLimitPreview(error.code ? error.message : t('limitCheckResult'), Boolean(error.code && error.code !== 'customer_changed'));
      if (!error.code || error.code === 'customer_changed') void load();
    }
  } finally {
    view.saving = false;
    if (!limitReview || limitReview === view) {
      $('#limit-cancel').disabled = false;
      $('#limit-save').classList.remove('is-loading');
    }
  }
};
function isNodeUpdateAvailable(current, latest) {
  if (!current || !latest) return false;
  const installed = current.split('.').map(Number);
  const target = latest.split('.').map(Number);
  const difference = target.findIndex((part, index) => part !== installed[index]);
  return difference !== -1 && target[difference] > installed[difference];
}

// The registered gateway ID is stable even when its published domain changes.
function gatewayLabel(gateway) {
  return gateway.alias ? gateway.alias + ' · ' + gateway.domain : gateway.domain;
}

function managedTunnels(policy = cachedState?.tunnel_policy) {
  return (policy?.gateways || []).filter(gateway => gateway.managed);
}
function accessGates(policy = cachedState?.tunnel_policy) {
  return (policy?.gateways || []).filter(gateway => gateway.managed || gateway.eligible);
}
function assignedIds(user) {
  return user.tunnels || (user.tunnel && user.tunnel !== '*' ? [user.tunnel] : []);
}
function matchesTunnel(user, filter) {
  if (!filter) return true;
  if (filter === '@all') return Boolean(user.tunnel_all);
  const ids = assignedIds(user);
  if (filter === '*') return !user.tunnel_all && !ids.length && !selectedNodeLabels(user);
  if (filter === '@multi') return !user.tunnel_all && ids.length > 1;
  return ids.includes(filter);
}
function accessLabel(user, policy = cachedState?.tunnel_policy) {
  const labels = assignedIds(user).map(id => {
    const gateway = policy?.gateways?.find(g => g.id === id);
    return gateway ? gatewayLabel(gateway) : (id === user.tunnel && user.tunnel_domain) || id;
  });
  if (user.tunnel_all) labels.unshift(t('accessAll'));
  return labels.join(' · ') || selectedNodeLabels(user) || t('tunnelReleased');
}
function accessCheck(value, label, checked, disabled) {
  const row = document.createElement('label');
  row.className = 'access-check';
  const input = document.createElement('input');
  input.type = 'checkbox';
  input.value = value;
  input.checked = checked;
  input.disabled = disabled;
  const text = document.createElement('span');
  text.textContent = label;
  row.append(input, text);
  return row;
}
function tunnelChecks(box, groups, checked, revoke = false) {
  box.replaceChildren(...groups.map(group => {
    const unavailable = !revoke && !group.ready;
    const label = gatewayLabel(group) + (unavailable ? ' · ' + t('tunnel_unavailable') : '');
    const selected = checked.includes(group.id);
    return accessCheck(group.id, label, selected, unavailable && !selected);
  }));
}
function checkedGates(box) {
  return Array.from(box.querySelectorAll('input:checked'), input => input.value);
}
function tunnelFilterOptions(select, groups) {
  const prior = select.value;
  select.replaceChildren(new Option(t('accessAny'), ''), new Option(t('tunnelReleased'), '*'),
    new Option(t('accessSeveral'), '@multi'), new Option(t('accessAll'), '@all'),
    ...groups.map(g => new Option(gatewayLabel(g), g.id)));
  if ([...select.options].some(option => option.value === prior)) select.value = prior;
}
function serverTargetLabel88(kind, name, count) {
  return [t(kind), name, Number.isInteger(count) ? fill('tunnelCount',{count}) : ''].filter(Boolean).join(' · ');
}
function tunnelTargetOptions(select, policy, selected, general, creating = false) {
  const choices = general ? [new Option(t('tunnelReleased'), creating ? '*' : '')] : [];
  const nodes = creating ? newServerNodes : [];
  if (managedTunnels(policy).length + nodes.length > 1 || selected === '@multi') {
    choices.push(new Option(t(creating ? 'newSeveral88' : 'accessSeveral'), '@multi'));
  }
  if (policy.gateways.some(g => g.eligible) || selected === '@all') choices.push(new Option(t('accessAll'), '@all'));
  if (nodes.length) {
    const option = new Option(t('nodeAll'), '@nodes');
    option.disabled = !nodes.some(n => n.ready);
    choices.push(option);
  }
  for (const gateway of creating ? policy.gateways : managedTunnels(policy)) {
    const ready = gateway.managed && gateway.ready && policy.hook_ready;
    const status = policy.hook_ready && gateway.probe_retry ? 'probeRetry' : 'tunnel_unavailable';
    const label = creating ? serverTargetLabel88('newTunnelType88', gatewayLabel(gateway), gateway.count)
      : gatewayLabel(gateway) + ' · ' + fill('tunnelCount', {count:gateway.count});
    const option = new Option(label + (ready ? '' : ' · ' + t(gateway.managed ? status : 'tunnelNotManaged')), gateway.id);
    // During creation, a previously verified gateway can be selected to run a
    // fresh check. The form remains invalid until the server confirms readiness.
    option.disabled = !ready && !(creating && gateway.managed && gateway.recheck && policy.hook_ready);
    choices.push(option);
  }
  for (const node of nodes) {
    const label = serverTargetLabel88('newNodeType88', nodeTitle(node), node.count) + (node.ready ? '' : ' · ' + t('unavailable'));
    const option = new Option(label, '@node:' + node.id);
    option.disabled = !node.ready;
    choices.push(option);
  }
  if (!choices.some(option => option.value === selected)) {
    choices.unshift(new Option(t('tunnelChoose'), ''));
    choices[0].disabled = true;
    selected = '';
  }
  select.replaceChildren(...choices);
  select.value = selected;
}
// Keep the routing decision tied to the policy that was shown when the form opened.
let newTunnelPolicy;
let newServerNodes = [];
let newNodeRequest = 0;
async function loadNewServerNodes() {
  const request = ++newNodeRequest;
  newServerNodes = [];
  const note = $('#new-node-note');
  note.hidden = false;
  note.dataset.i18n = 'loading';
  note.textContent = t('loading');
  try {
    const data = await api('/api/nodes/access');
    if (request !== newNodeRequest || $('#add-form-wrap').classList.contains('hidden')) return;
    if (!Array.isArray(data.nodes)) throw new Error(t('newNodesError88'));
    newServerNodes = data.nodes.filter(node => node.id !== 'local');
    note.hidden = true;
  } catch {
    if (request !== newNodeRequest) return;
    note.dataset.i18n = 'newNodesError88';
    note.textContent = t('newNodesError88');
  }
  renderNewTunnel();
}
function newServerChecks(box, select, policy, checked) {
  const options = [...select.options].filter(option => option.value && !['*','@multi'].includes(option.value)
    && !policy.gateways.some(g => g.id === option.value && !g.managed));
  box.replaceChildren(...options.map(option => {
    const row = document.createElement('label');
    row.className = 'access-check';
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.value = option.value;
    input.checked = checked.includes(option.value);
    // Rechecking a gateway is only available in single-server mode.
    input.disabled = !input.checked && (option.disabled || policy.gateways.some(g => g.id === option.value && !g.ready));
    const label = document.createElement('span');
    label.textContent = option.text;
    row.append(input, label);
    return row;
  }));
}
function renderNewTunnel(reset = false) {
  const select = $('#new-tunnel');
  const open = !$('#add-form-wrap').classList.contains('hidden');
  const latest = cachedState?.tunnel_policy;
  if (!open || reset || (latest?.revision && latest.revision === newTunnelPolicy?.revision)) newTunnelPolicy = latest;
  const policy = newTunnelPolicy?.gateways ? newTunnelPolicy : {gateways:[]};
  const enabled = Boolean(policy.gateways.length || (open && newServerNodes.length));
  const box = $('#new-tunnel-list');
  if (!open || reset || !enabled) box.replaceChildren();
  $('#new-tunnel-field').hidden = !enabled && (!open || $('#new-node-note').hidden);
  select.hidden = select.disabled = !enabled;
  if (!enabled) {
    for (const el of [box, $('#new-tunnel-hint'), $('#new-tunnel-issue'), $('#new-tunnel-recheck')]) el.hidden = true;
    select.setCustomValidity('');
    return select.replaceChildren();
  }
  const initial = managedTunnels(policy).length ? policy.default : '*';
  const selected = open && !reset && select.options.length ? select.value : initial;
  select.required = true;
  tunnelTargetOptions(select, policy, selected, !policy.default, true);
  const checked = box.childElementCount ? checkedGates(box) : [selected];
  newServerChecks(box, select, policy, checked);
  renderNewTunnelIssue();
}
const localProbeLabels = {
  ok:'probeHubOk', cert:'probeHubCert', tcp:'probeHubTcp', timeout:'probeHubTimeout', tls:'probeHubTls',
  tcp_timeout:'probeHubTcpTimeout', tls_timeout:'probeHubTlsTimeout',
};
function timeoutDiagnosis(report) {
  if (report?.error !== 'public_timeout' || report.probe_retry) return '';
  if (typeof report.tls_local !== 'string' || !Object.hasOwn(localProbeLabels, report.tls_local)) return '';
  return t('probeExternalTimeout') + ' ' + t(localProbeLabels[report.tls_local]);
}
// A direct node grant must never inherit the default tunnel. Only the
// multiple-server option may send both types of grant in one request.
function newServerSelection() {
  const select = $('#new-tunnel');
  const multi = select.value === '@multi';
  const values = multi ? checkedGates($('#new-tunnel-list')) : select.value ? [select.value] : [];
  const nodes = values.filter(v => v.startsWith('@node:')).map(v => v.slice(6));
  const tunnels = values.filter(v => v !== '*' && !v.startsWith('@'));
  return {multi, nodes, tunnels, allNodes:values.includes('@nodes'), all:values.includes('@all')};
}
function renderNewTunnelIssue() {
  const select = $('#new-tunnel');
  const policy = newTunnelPolicy;
  const gateway = policy?.gateways?.find(row => row.id === select.value);
  const stale = policy?.revision !== cachedState?.tunnel_policy?.revision;
  const {multi, nodes, tunnels, allNodes, all} = newServerSelection();
  const box = $('#new-tunnel-list');
  const hint = $('#new-tunnel-hint');
  box.hidden = !multi;
  hint.hidden = !multi && !all && !allNodes;
  hint.textContent = [all && t('accessAllHint'), allNodes && t('newNodesAll88')].filter(Boolean).join(' ') || t('tunnelAccessHint');
  const reason = stale ? 'tunnel_changed' : (gateway || multi || all || allNodes || nodes.length) && policy?.hook_ready === false ? 'tunnel_hook'
    : multi && !tunnels.length && !nodes.length && !all && !allNodes ? 'nodeChoose'
    : (allNodes && !newServerNodes.some(n => n.ready)) || nodes.some(id => !newServerNodes.some(n => n.id === id && n.ready)) ? 'node_unavailable'
    : multi && tunnels.some(id => !policy?.gateways?.some(g => g.id === id && g.managed && g.ready)) ? 'tunnel_unavailable'
    : gateway && (!gateway.ready || !gateway.managed) ? probeLabels[gateway.error] || tunnelErrors[gateway.error] || 'tunnel_unavailable' : '';
  const issue = $('#new-tunnel-issue');
  const retry = reason === 'probeTimeout' && gateway.probe_retry === true;
  const diagnosis = reason === 'probeTimeout' && timeoutDiagnosis(gateway);
  issue.hidden = !reason;
  issue.dataset.level = retry ? 'retry' : 'error';
  issue.textContent = retry || diagnosis ? (diagnosis || t('probeTimeoutRetry')) + ' ' + t('probePaused') : reason ? t(reason) : '';
  select.setCustomValidity(issue.textContent);
  $('#new-tunnel-recheck').hidden = stale || !policy?.hook_ready || !gateway?.managed || gateway.ready || !gateway.recheck;
}
$('#new-tunnel').onchange = event => {
  const value = event.currentTarget.value;
  if (value !== '@multi') {
    for (const input of $('#new-tunnel-list').querySelectorAll('input')) input.checked = input.value === value;
  }
  renderNewTunnelIssue();
};
$('#new-tunnel-list').onchange = event => {
  const choice = event.target;
  // “All” includes future servers. Keep each family independent and make
  // the latest explicit click replace any conflicting selection.
  if (choice.checked) {
    const family = value => value.startsWith('@node') ? '@nodes' : '@all';
    const all = family(choice.value);
    for (const input of event.currentTarget.querySelectorAll('input:checked')) {
      if (input !== choice && family(input.value) === all && (input.value === all || choice.value === all)) input.checked = false;
    }
  }
  renderNewTunnelIssue();
};
$('#new-tunnel-recheck').onclick = event => {
  const button = event.currentTarget;
  if (!button.disabled && !button.hidden) return recheckTunnel($('#new-tunnel').value, newTunnelPolicy?.revision);
};
function syncRecheckButtons() {
  for (const button of document.querySelectorAll('#new-tunnel-recheck, [data-recheck-id], [data-recover-id]')) {
    const active = button.dataset.recoverId ? button.dataset.recoverId === recoveringTunnel
      : checkingTunnel !== null && (button.dataset.recheckId || $('#new-tunnel').value) === checkingTunnel;
    setBusy(button, active);
    button.disabled = checkingTunnel !== null || recoveringTunnel !== null;
    button.setAttribute('aria-busy', String(active));
  }
}

const recoveryLabels = {
  busy:'recoverBusy', cooldown:'recoverCooldown', unsafe:'recoverUnsafe', healthy:'recoverHealthy',
  pending:'recoverPending', restarted:'recoverRestarted', failed:'recoverFailed',
};
function canRecoverTunnel(row, metric) {
  const timeouts = ['timeout', 'tcp_timeout', 'tls_timeout'];
  return row?.managed && row.recheck && !row.ready && !row.probe_retry && row.error === 'public_timeout'
    && timeouts.includes(row.tls_local) && metric?.connected && metric.wireguard === true
    && metric.phase === 'failed' && metric.error === 'public_timeout' && !metric.probe_retry
    && (!metric.tls_local || timeouts.includes(metric.tls_local))
    && !recoveryReceipt?.blocked;
}

async function recoverTunnel(gateway, revision) {
  if (checkingTunnel !== null || recoveringTunnel !== null) return;
  const original = managedTunnels().find(row => row.id === gateway);
  const current = () => revision && revision === cachedState?.tunnel_policy?.revision &&
    managedTunnels().find(row => row.id === gateway && row.domain === original?.domain);
  if (!canRecoverTunnel(current(), tunnelMetrics.get(gateway))) return toast(t('tunnel_changed'), true);
  recoveringTunnel = gateway;
  syncRecheckButtons();
  let verify = false;
  try {
    const message = fill('recoverConfirm', {domain:original.domain}) + '\n\n' + t('recoverWarning');
    if (!await askAction({title:'recoverMain', message, confirmLabel:'recoverMain', danger:true})) return;
    if (!canRecoverTunnel(current(), tunnelMetrics.get(gateway))) return toast(t('tunnel_changed'), true);
    let status = 'failed', local = null;
    try {
      const result = await api('/api/tunnel-recover', 'POST', {gateway, revision, confirm:'restart_ocserv'});
      const key = result?.recovery_status;
      if (typeof key === 'string' && Object.hasOwn(recoveryLabels, key)) status = key;
      // Restarting the shared service invalidates the overview timestamp.
      // Avoid reloading the full settings form or changing unsaved edits.
      if (status === 'restarted' && cachedState?.service) {
        const since = typeof result.service_since === 'string' ? result.service_since : '';
        cachedState.service = {...cachedState.service, active:'active', since};
        $('#service-status').textContent = t('active');
        $('#service-dot').classList.add('online');
        $('#service-since').textContent = since || t('serviceStartUnknown');
      }
      if (['pending','unsafe'].includes(status) && typeof result.tls_local === 'string'
          && Object.hasOwn(localProbeLabels, result.tls_local)) local = result.tls_local;
    } catch {
      // The service may already have restarted. Never repeat a lost request.
    }
    const row = current();
    if (!row) return toast(t('tunnel_changed'), true);
    verify = ['healthy','restarted'].includes(status) && row.recheck && !row.ready;
    // A restart affects every gateway. After an uncertain response require a
    // fresh public check before offering another restart on any card.
    recoveryReceipt = {gateway, revision, domain:row.domain, status, blocked:verify || ['pending','failed'].includes(status)};
    if (recoveryReceipt.blocked || local) {
      tunnelRecheckVersion++;
      const before = cachedState.tunnel_policy;
      const policy = {...before, gateways:before.gateways.map(item =>
        item === row && item.error === 'public_timeout' ? {...item, tls_local:verify ? 'ok' : local} : item)};
      cachedState = {...cachedState, tunnel_policy:policy};
      reconcileTunnelProbes(before, policy, gateway);
      renderTunnelAccess();
    } else renderTunnelCards();
    toast(t(recoveryLabels[status]), ['unsafe','failed'].includes(status));
  } finally {
    recoveringTunnel = null;
    syncRecheckButtons();
  }
  if (verify) await recheckTunnel(gateway, revision, true);
}
async function recheckTunnel(gateway, revision, fromCard = false) {
  if (checkingTunnel !== null || recoveringTunnel !== null) return;
  const original = managedTunnels().find(row => row.id === gateway);
  if (!revision || revision !== cachedState?.tunnel_policy?.revision || !original?.recheck || original.ready) {
    return toast(t('tunnel_changed'), true);
  }
  checkingTunnel = gateway;
  syncRecheckButtons();
  try {
    const policy = await api('/api/tunnel-recheck', 'POST', {gateway, revision});
    const result = managedTunnels(policy).find(row => row.id === gateway);
    if (revision !== cachedState?.tunnel_policy?.revision || revision !== policy.revision || result?.domain !== original.domain) {
      return toast(t('tunnel_changed'), true);
    }
    if (policy.recheck_status === 'busy') return toast(t('probeBusy'));
    if (policy.recheck_status === 'cooldown') return toast(t('probeCooldown'));
    if (recoveryReceipt?.gateway === gateway && recoveryReceipt.revision === revision) {
      recoveryReceipt.blocked = false;
      if (!['healthy','restarted'].includes(recoveryReceipt.status)) recoveryReceipt = null;
    }
    // Older background reads must not restore an error after this verification.
    tunnelRecheckVersion++;
    reconcileTunnelProbes(cachedState.tunnel_policy, policy, gateway);
    cachedState = {...cachedState, tunnel_policy:policy};
    renderTunnelAccess();
    if (!fromCard && ($('#new-tunnel').value !== gateway || $('#add-form-wrap').classList.contains('hidden'))) return;
    if (!policy.hook_ready) return toast(t('tunnel_hook'), true);
    if (result.ready) return toast(t('probeReady'));
    const retry = result.probe_retry && result.error === 'public_timeout';
    const label = Object.hasOwn(probeLabels, result.error) ? probeLabels[result.error] : 'tunnel_unavailable';
    toast(timeoutDiagnosis(result) || t(retry ? 'probeTimeoutRetry' : label), !retry);
  } catch (error) {
    toast(t(Object.hasOwn(tunnelDiagnosticWords, error.code) ? error.code : 'probeNetwork'), true);
  } finally {
    checkingTunnel = null;
    syncRecheckButtons();
  }
}
$('#manage-tunnels').onclick = event => {
  event.preventDefault();
  $('#add-form-wrap').classList.add('hidden');
  showView('nodes');
  $('#server-groups').scrollIntoView({block:'start'});
};
function renderTunnelAccess() {
  const policy = cachedState?.tunnel_policy;
  const groups = accessGates(policy);
  for (const button of document.querySelectorAll('#customer-bulk-access,#gateway-bulk-access')) {
    button.hidden = !groups.length && !policy?.revision;
    button.disabled = !policy?.hook_ready || !cachedState?.users?.length;
  }
  const filter = $('#tunnel-filter');
  $('#tunnel-filter-field').hidden = !groups.length;
  tunnelFilterOptions(filter, groups);
  if (!groups.length) filter.value = '';
  renderNewTunnel();
  renderTunnelCards();
  if (tunnel?.domain) renderTunnel();
}

function selectedPrivate() {
  return Boolean(cachedState?.tunnel_policy?.gateways?.some(g => g.id === tunnel?.domain && g.managed));
}

const probeLabels = {dns:'probeDns', public_tcp:'probeTcp', public_tls:'probeTls', public:'probeNetwork',
  public_handshake:'probeHandshake', public_timeout:'probeTimeout', public_expired:'probeExpired',
  public_name:'probeName', public_banned:'probeBanned',
  hub_cert:'probeCert', hub_install:'probeInstall', wireguard:'probeForward'};

// A newer policy can supersede an earlier public check without changing the
// route, WireGuard status, session counts or byte counters.
function reconcileTunnelProbes(previous, policy, checked = null) {
  if (!policy?.revision || previous?.revision !== policy.revision) return;
  for (const gateway of policy?.gateways || []) {
    // An expired or missing local certificate may also disable rechecks.
    if (!gateway.managed || (!gateway.ready && !gateway.recheck && gateway.error !== 'hub_cert')) continue;
    const before = previous.gateways.find(item => item.id === gateway.id);
    if (gateway.id !== checked && before?.error !== 'public_timeout') continue;
    const update = report => {
      if (!report?.connected || report.phase !== 'failed'
          || (gateway.id !== checked && report.error !== 'public_timeout')
          || !(report.error === 'dns' || report.error?.startsWith('public'))) return report;
      return gateway.ready ? {...report, phase:'complete', error:null, probe_retry:false, tls_local:null, tls:true}
        : {...report, error:gateway.error, probe_retry:gateway.probe_retry, tls_local:gateway.tls_local, tls:false};
    };
    if (tunnelMetrics.has(gateway.id)) tunnelMetrics.set(gateway.id, update(tunnelMetrics.get(gateway.id)));
    if (tunnel?.domain === gateway.id && tunnel.mode === 'automatic' && !tunnel.removing
        && tunnel.applied?.domain === gateway.domain && tunnel.applied.id === tunnel.desired?.id) {
      tunnel = update(tunnel);
    }
  }
}

function gatewayHealth(gateway, metric) {
  // A verified handshake does not prove that the public hostname serves TLS.
  if (!metric) return ['', 'tunnelNoStats'];
  if (!metric.connected) return ['complete','failed'].includes(metric.phase) ? ['down','tunnelSyncOff'] : ['', 'tunnelAwaiting'];
  if (metric.wireguard === false || metric.error === 'wireguard') return ['down', 'tunnelWgDown'];
  if (metric.wireguard === true) return ['up', 'tunnelWgOk'];
  return ['', !gateway.ready && tunnelStages.includes(metric.phase) ? 'tunnelAwaiting' : 'tunnelNoStats'];
}

function gatewayIssue(metric) {
  if (!metric?.connected) return '';
  const retry = metric.phase === 'failed' && metric.probe_retry;
  const label = metric.phase === 'failed' ? probeLabels[metric.error] || 'probeNetwork'
    : metric.phase === 'unconfirmed' ? 'tunnelUnconfirmed'
    : metric.wireguard && tunnelStages.includes(metric.phase) ? 'tunnelAwaiting' : '';
  if (!label) return '';
  const retryTimeout = retry && metric.error === 'public_timeout';
  const parts = [(label === 'probeTimeout' && timeoutDiagnosis(metric)) || t(retryTimeout ? 'probeTimeoutRetry' : label)];
  if (retry && !retryTimeout) parts.push(t('probeRetry'));
  return `<div class="gateway-probe" data-level="${retry || metric.phase !== 'failed' ? 'retry' : 'error'}">${escapeHtml(parts.join(' · '))}</div>`;
}

// Keep UI ordering separate from routing and customer grant order. Older agents may
// lack a registration time. A recent heartbeat is not evidence of a recent install.
function serverDate90(item) {
  return Number.isSafeInteger(item?.registered_at) && item.registered_at > 0 ? item.registered_at : 0;
}
function byNewestServer90(a, b) {
  return serverDate90(b) - serverDate90(a);
}
function foldServer90(text) {
  return String(text || '').toLowerCase().replace(/i\u0307|ı/g, 'i');
}
function serverTime90(item) {
  const at = serverDate90(item);
  if (!at) return '';
  const day = new Date(Date.now() + serverOffset * 1000);
  const added = new Date(at * 1000).toDateString();
  const today = added === day.toDateString();
  day.setDate(day.getDate() - 1);
  const yesterday = added === day.toDateString();
  const stamp = today || yesterday
    ? t(today ? 'serverToday90' : 'serverYesterday90') + ' ' + dateText(at,{timeStyle:'short'})
    : dateText(at,{dateStyle:'short',timeStyle:'short'});
  return `<small class="server-time"><svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.5"/><path d="M8 4v4l3 2"/></svg>${escapeHtml(stamp)}</small>`;
}

const cardSearch = $('#gateway-search');
const cardOrder = $('#gateway-sort');
const serverPageSize = 12;
let serverPage = 1;
function changeServerPage(page, scroll = false) {
  serverPage = page;
  renderTunnelCards(true);
  if (scroll) {
    $('#access-heading').focus({preventScroll:true});
    $('#tunnel-access').scrollIntoView({block:'start'});
  }
}
cardSearch.oninput = cardOrder.onchange = () => changeServerPage(1);
$('#server-next').onclick = () => changeServerPage(serverPage + 1, true);
$('#server-prev').onclick = () => changeServerPage(serverPage - 1, true);

function serverRows90(gateways, paging) {
  const nodes = nodeRouting?.nodes || [];
  const rows = [...gateways.map(item => ({item, node:false})),
    ...nodes.slice().reverse().map(item => ({item, node:true}))];
  const query = foldServer90(cardSearch.value.trim());
  const rank = ({item, node}) => {
    const metric = node ? item : tunnelMetrics.get(item.id);
    if (cardOrder.value === 'online') return metric?.online ?? -1;
    if (cardOrder.value === 'most') return item.count ?? -1;
    if (cardOrder.value === 'fewest') return -(item.count ?? Infinity);
    if (cardOrder.value === 'pinned') return Number(!!item.pinned);
    if (cardOrder.value === 'issues') {
      if (node) {
        if (item.status === 'offline' || item.status === 'certificate' || item.update?.phase === 'failed') return 3;
        return item.status !== 'ready' || item.maintenance || item.usage_pending ? 2 : 0;
      }
      if (metric?.unlinked_sessions || metric?.phase === 'failed' || metric?.tls === false ||
          gatewayHealth(item, metric)[0] === 'down' || item.error) return 3;
      if (!item.ready || metric?.tls == null || metric.wireguard == null) return 2;
      if (item.capacity > 0 && item.count >= item.capacity) return 1;
    }
    return 0;
  };
  const visible = rows.filter(({item,node}) => !query ||
    foldServer90(node ? nodeTitle(item) : gatewayLabel(item)).includes(query));
  visible.sort((a,b) => rank(b) - rank(a) || byNewestServer90(a.item, b.item) ||
    Number(!!b.item.pinned) - Number(!!a.item.pinned));
  // A poll can push a card across the page boundary when sorting by load.
  // Keep the open editor in the DOM until the operator changes the filter or page.
  const editing = !paging && $('#tunnel-settings').closest('.tunnel-card-slot');
  if (editing) {
    const index = visible.findIndex(row => !row.node && row.item.id === tunnelGateway);
    if (index >= 0) serverPage = Math.floor(index / serverPageSize) + 1;
  }
  const result = paginateCustomers(visible,serverPage,serverPageSize);
  serverPage = result.page;
  $('#server-count').textContent = String(rows.length);
  $('#server-pages').hidden = result.pages < 2;
  $('#server-prev').disabled = serverPage === 1;
  $('#server-next').disabled = serverPage === result.pages;
  $('#server-range').textContent = `${result.start}–${result.end} / ${result.total}`;
  $('#gateway-empty').hidden = result.total > 0;
  $('#gateway-empty').textContent = t(rows.length ? 'cardEmpty' : nodeRouting ? 'serverEmpty90' : 'loading');
  return result.rows;
}

function editGatewayDisplay(id) {
  const dialog = $('#gateway-display');
  const policy = cachedState?.tunnel_policy;
  const item = policy?.gateways?.find(row => row.id === id);
  if (!item || !policy.revision || dialog.open) return;
  const form = $('#gateway-display-form');
  const {alias, public_name:publicName, capacity, pinned} = form.elements;
  const originalPublicName = item.public_name || '';
  const error = $('#gateway-display-error');
  const save = $('#gateway-display-save');
  $('#gateway-display-host').textContent = item.domain;
  alias.value = item.alias || '';
  publicName.value = originalPublicName;
  capacity.value = item.capacity || '';
  pinned.checked = item.pinned === true;
  error.hidden = true;
  const showError = message => {
    error.textContent = message;
    error.hidden = false;
  };
  $('#gateway-display-cancel').onclick = () => closeModal(dialog);
  form.onsubmit = async event => {
    event.preventDefault();
    if (save.disabled || dialog.classList.contains('is-closing')) return;
    if (policy.revision !== cachedState?.tunnel_policy?.revision) return showError(t('tunnel_changed'));
    const payload = {gateway:id, revision:policy.revision, alias:alias.value.trim(),
      capacity:Number(capacity.value), pinned:pinned.checked};
    if ([...payload.alias].length > 48 || /\p{Cc}/u.test(payload.alias)) return showError(t('cardAliasHint'));
    const label = publicName.value.trim().replace(/ +/g, ' ');
    if (label !== originalPublicName) {
      if (label && ([...label].length > 48 || !/\p{L}/u.test(label) ||
          /[^\p{L}0-9 ]/u.test(label) || /^0x[0-9a-f]+$/i.test(label))) {
        publicName.focus();
        return showError(t('cardPublicInvalid'));
      }
      payload.public_name = label;
    }
    error.hidden = true;
    for (const control of form.elements) control.disabled = true;
    setBusy(save,true);
    try {
      const result = await api('/api/tunnel-display', 'POST', payload);
      if (!result?.revision || !result.gateways?.some(g => g.id === id)) throw new Error(t('health_invalid'));
      await closeModal(dialog);
      // Discard any older /customers poll before applying the returned presentation.
      if (cachedState?.tunnel_policy?.revision === policy.revision) {
        cachedState = {...cachedState, tunnel_policy:result};
        renderTunnelAccess();
        customerListDirty = true;
      } else {
        await syncCustomers({force:true, reportError:true});
      }
      toast(t('cardSaved'));
    } catch (failure) {
      showError(failure.message);
    } finally {
      for (const control of form.elements) control.disabled = false;
      setBusy(save,false);
    }
  };
  dialog.showModal();
}

function serverDot90(state, text) {
  const hint = escapeHtml(text);
  return `<span class="status-dot ${state}" role="img" aria-label="${hint}" title="${hint}"></span>`;
}

function serverTools90(name, count, limit, isNode = false) {
  const title = escapeHtml(t('nodeMore'));
  let description = title, bar = title;
  if (Number.isSafeInteger(limit) && limit > 0 && Number.isSafeInteger(count) && count >= 0) {
    const fraction = count / limit;
    const level = fraction >= 1 ? 'full' : fraction >= .8 ? 'busy' : 'ok';
    const capacity = escapeHtml(t(isNode ? 'serverSessions90' : 'cardTarget'));
    description += ' · ' + capacity + ' ' + count + ' / ' + limit;
    bar = `<span class="gateway-capacity" data-level="${level}" title="${capacity}">
      <span>${isNode ? escapeHtml(t('tunnelSessionsCount')) : capacity} ${count} / ${limit}</span>
      <progress max="${limit}" value="${Math.min(count,limit)}" aria-label="${capacity}"></progress>
      <span>${customerFormats().percent.format(fraction)}</span>
    </span>`;
  }
  return `<summary title="${title}" aria-label="${description} · ${name}">${bar}
    <svg viewBox="0 0 16 16" aria-hidden="true"><path d="m3 6 5 5 5-5"/></svg></summary>`;
}

function renderTunnelCards(paging = false) {
  const policy = cachedState?.tunnel_policy;
  if (recoveryReceipt) {
    const target = managedTunnels(policy).find(row => row.id === recoveryReceipt.gateway && row.domain === recoveryReceipt.domain);
    if (!target || recoveryReceipt.revision !== policy.revision) recoveryReceipt = null;
    else if (target.ready) {
      recoveryReceipt.blocked = false;
      if (!['healthy','restarted'].includes(recoveryReceipt.status)) recoveryReceipt = null;
    }
  }
  const list = $('#tunnel-access-list');
  $('#access-unavailable').hidden = !policy?.gateways?.length || Boolean(policy.hook_ready);
  const bytes = value => Number.isFinite(value) ? trafficText(value) : '—';
  const stat = (title, value, gateway, online = false) => `<div><dt>${escapeHtml(t(title))}</dt><dd${online && value > 0 ? ' class="is-online"' : ''}>${gateway
    ? `<button type="button" class="gateway-online-link" ${online ? 'data-presence-gateway' : 'data-assigned-gateway'}="${escapeHtml(gateway.id)}" aria-label="${escapeHtml(t(online ? 'onlineNow' : title) + ' · ' + gatewayLabel(gateway))}" ${online ? 'aria-haspopup="dialog" aria-controls="presence-dialog"' : ''}>${Number.isFinite(value) ? value : '—'}<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m6 3 5 5-5 5"/></svg></button>`
    : Number.isFinite(value) ? value : '—'}</dd></div>`;
  const markup = serverRows90(policy?.gateways || [], paging).map(({item, node}) => {
    if (node) return nodeCard90(item);
    const gateway = item;
    const metric = tunnelMetrics.get(gateway.id);
    const [health, label] = gatewayHealth(gateway, metric);
    const tls = metric?.tls === true ? 'up' : metric?.tls === false ? 'down' : '';
    const tlsLabel = tls === 'up' ? 'testOk' : tls === 'down' ? 'testFail' : 'tunnelNoStats';
    const state = health === 'down' || tls === 'down' || gateway.error ? 'offline' :
      gateway.ready && health === 'up' && tls === 'up' ? 'online' : 'unconfirmed';
    const signal = value => value === 'up' ? '✓' : value === 'down' ? '×' : '—';
    const recheck = policy.revision && gateway.managed && !gateway.ready && gateway.recheck
      && metric?.connected && metric.phase === 'failed' && health !== 'down';
    const recover = recheck && canRecoverTunnel(gateway, metric);
    const receipt = recoveryReceipt?.gateway === gateway.id ? recoveryReceipt.status : null;
    const publicPending = !gateway.ready && ['healthy', 'restarted'].includes(receipt);
    const disabled = !policy.hook_ready || (!gateway.managed && (!gateway.ready || health === 'down' || metric?.phase === 'failed'));
    const id = escapeHtml(gateway.id);
    const e = escapeHtml;
    const name = e(gatewayLabel(gateway));
    const edit = e(t('cardEdit'));
    const settings = e(t('tunnelOptions'));
    const platform = hostLabel(gateway.host_platform);
    const canMoveOut = gateway.managed && gateway.count > 0;
    return `<div class="tunnel-card-slot" data-server-key="tunnel:${id}"><article class="access-card" aria-label="${name}">
      <header>
        <div class="gateway-identity">
          <div class="gateway-title">
            ${gateway.pinned ? `<span class="gateway-pin" role="img" aria-label="${e(t('cardPinned'))}">${customerActionIcon('pin')}</span>` : ''}
            ${serverDot90(state, 'WireGuard · ' + t(label) + ' · TLS · ' + t(tlsLabel))}
            <strong>${e(gateway.alias || gateway.domain)}</strong>
            <span class="server-type">${e(t('newTunnelType88'))}</span>
            ${policy.default === gateway.id ? `<span class="gateway-default" title="${e(t('tunnelDefault'))}">${e(t('cardDefault'))}</span>` : ''}
          </div>
          ${gateway.alias ? `<small class="gateway-domain">${e(gateway.domain)}</small>` : ''}
          ${serverTime90(gateway)}
        </div>
        <button type="button" class="gateway-icon" data-display-id="${id}" title="${edit}" aria-label="${edit} · ${name}" aria-haspopup="dialog" aria-controls="gateway-display">${customerActionIcon('pencil')}</button>
        <button type="button" class="gateway-icon" data-tunnel-id="${id}" title="${settings}" aria-label="${settings} · ${name}" aria-controls="tunnel-settings" ${tunnelSaving || keyBusy ? 'disabled' : ''}>${customerActionIcon('controls')}</button>
      </header>
      ${gatewayIssue(metric)}
      ${recheck ? `<button type="button" class="button ghost" data-recheck-id="${id}" data-revision="${escapeHtml(policy.revision)}"
        aria-label="${escapeHtml(t('probeAgain') + ' · ' + gateway.domain)}">${escapeHtml(t('probeAgain'))}</button>` : ''}
      ${receipt ? `<small data-recovery-status="${receipt}" role="status">${escapeHtml(t(recoveryLabels[receipt]) + (publicPending ? ' ' + t('recoverPublic') : ''))}</small>` : ''}
      ${recover ? `<small>${escapeHtml(t('recoverWarning'))}</small>
        <button type="button" class="button danger" data-recover-id="${id}" data-revision="${escapeHtml(policy.revision)}"
          aria-haspopup="dialog" aria-label="${escapeHtml(t('recoverMain') + ' · ' + gateway.domain)}">${escapeHtml(t('recoverMain'))}</button>` : ''}
      <dl class="gateway-stats">
        ${stat('tunnelAssignedCount',gateway.count,gateway.managed || gateway.eligible ? gateway : null)}
        ${stat('tunnelOnlineCount',metric?.online,gateway,true)}
        ${stat('tunnelSessionsCount',metric?.sessions)}
      </dl>
      ${metric?.unlinked_sessions > 0 ? `<small class="gateway-unlinked">${e(fill('cardUnlinked',{count:metric.unlinked_sessions}))}</small>` : ''}
      <details class="server-tools">
        ${serverTools90(name, gateway.count, gateway.capacity)}
        <div class="server-actions">
          ${platform ? `<small class="gateway-domain gateway-platform muted">${e(platform)}</small>` : ''}
          <div class="gateway-scope">
            <small>${e(t(gateway.managed ? 'tunnelRestricted' : 'tunnelReleased'))}</small>
            <span class="gateway-health" data-status="${health}" role="img" title="WireGuard · ${e(t(label))}" aria-label="WireGuard · ${e(t(label))}">WG ${signal(health)}</span>
            <span class="gateway-tls" data-status="${tls}" role="img" title="TLS · ${e(t(tlsLabel))}" aria-label="TLS · ${e(t(tlsLabel))}">TLS ${signal(tls)}</span>
          </div>
          <div class="server-traffic">
            <span>${e(t('monitorToday'))}<b>${e(gatewayGB(metric?.today_bytes))}</b></span>
            <span>${e(t('monitorMonth'))}<b>${e(gatewayGB(metric?.month_bytes))}</b></span>
          </div>
          <div class="gateway-totals">
            <p>${e(t('monitorVolumeHint'))}</p>
            <b>${e(t('tunnelWgTotals'))}</b>
            <span><span>↓ ${bytes(metric?.rx)}</span><span>↑ ${bytes(metric?.tx)}</span></span>
            <p>${e(t('tunnelWgTotalsHelp'))}</p>
          </div>
          <div class="gateway-controls${canMoveOut ? ' gateway-pair' : ''}">
            ${canMoveOut ? `<button type="button" class="button ghost" data-source-id="${id}" aria-label="${e(t('sourceManage'))} · ${name}" aria-haspopup="dialog" aria-controls="access-dialog" ${disabled?'disabled':''}>${e(t('sourceManage'))}</button>` : ''}
            <button type="button" class="button primary" data-access-id="${id}" ${disabled?'disabled':''}>${e(t(gateway.managed?'sourceHere':'tunnelProtect'))}</button>
          </div>
          ${gateway.managed && gateway.ready ? `<button type="button" class="button ghost move-here" data-move-tunnel="${id}" aria-haspopup="dialog" ${disabled?'disabled':''}>${e(t('moveHere86'))}</button>` : ''}
          ${conversionButton('gateway', gateway)}
        </div>
      </details>
    </article></div>`;
  }).join('');
  if (markup === previousCards) return;
  previousCards = markup;
  const expanded = new Set([...list.querySelectorAll('.server-tools[open]')]
    .map(el => el.closest('[data-server-key]').dataset.serverKey));
  const focus = document.activeElement;
  const focusedCard = focus.closest('article')?.closest('[data-server-key]');
  const slot = $('#tunnel-settings').closest('.tunnel-card-slot');
  let editorTop = null;
  if (!slot) {
    list.innerHTML = markup;
  } else {
    // Rebuild live statistics around the editor, never detach its inputs.
    // Reparenting an active input closes the mobile keyboard and loses focus.
    const activeId = slot.querySelector('[data-tunnel-id]').dataset.tunnelId;
    const template = document.createElement('template');
    template.innerHTML = markup;
    const fresh = [...template.content.children];
    const index = fresh.findIndex(item => item.dataset.serverKey === 'tunnel:' + activeId);
    if (index < 0) {
      closeInlineTunnel(false);
      list.replaceChildren(...fresh);
    } else {
      const bounds = $('#tunnel-settings').getBoundingClientRect();
      if (bounds.top < innerHeight && bounds.bottom > 0 && !cardSearch.matches(':focus') && !cardOrder.matches(':focus')) {
        editorTop = bounds.top;
      }
      slot.querySelector('.access-card').replaceWith(fresh[index].querySelector('.access-card'));
      for (const item of [...list.children]) if (item !== slot) item.remove();
      slot.before(...fresh.slice(0,index));
      slot.after(...fresh.slice(index + 1));
    }
  }
  syncRecheckButtons();
  for (const card of list.children) {
    const button = card.querySelector('[data-tunnel-id]');
    if (button) button.setAttribute('aria-expanded', String(card.contains($('#tunnel-settings'))));
    if (expanded.has(card.dataset.serverKey)) card.querySelector('.server-tools').open = true;
    if (focusedCard?.dataset.serverKey === card.dataset.serverKey) {
      // Restore only the exact action after polling, never the same position on a different server.
      const key = Object.keys(focus.dataset)[0];
      const target = focus.matches('summary') ? card.querySelector('.server-tools summary') :
        key && [...card.querySelectorAll('button')].find(el => el.dataset[key] === focus.dataset[key]);
      (target || card.querySelector('.server-tools summary')).focus({preventScroll:true});
    }
  }
  if (editorTop !== null) window.scrollBy({top:$('#tunnel-settings').getBoundingClientRect().top - editorTop,behavior:'instant'});
}

async function loadTunnelMetrics() {
  const policy = cachedState?.tunnel_policy;
  const version = tunnelRecheckVersion;
  try {
    const result = await api('/api/tunnel-metrics');
    if (version !== tunnelRecheckVersion) return;
    tunnelMetrics = new Map((result.gateways || []).map(row => [row.id, row]));
    if (policy !== cachedState?.tunnel_policy) reconcileTunnelProbes(policy, cachedState?.tunnel_policy);
  } catch {
    if (version !== tunnelRecheckVersion) return;
    // The last sample cannot be presented as a live connection after a failed poll.
    tunnelMetrics.clear();
  }
  renderTunnelCards();
  if (tunnel?.domain) renderTunnelFeedback();
}

$('#tunnel-access-list').onclick = event => {
  const convert = event.target.closest('button[data-convert-gateway]');
  if (convert) return openServerConversion('gateway', convert.dataset.convertGateway);
  const move = event.target.closest('button[data-move-tunnel]');
  if (move) return openTunnelAccess(undefined, undefined, undefined, {tunnel:move.dataset.moveTunnel});
  const display = event.target.closest('button[data-display-id]');
  if (display) return editGatewayDisplay(display.dataset.displayId);
  const assigned = event.target.closest('button[data-assigned-gateway]');
  if (assigned) {
    const filter = $('#tunnel-filter');
    filter.value = assigned.dataset.assignedGateway;
    if (!filter.value) return toast(t('tunnel_changed'),true);
    $('#customer-search').value = '';
    $('#customer-filter').value = 'all';
    customerPage = 1;
    customerListDirty = true;
    showView('customers');
    filter.scrollIntoView({block:'center'});
    filter.focus({preventScroll:true});
    return;
  }
  const recover = event.target.closest('button[data-recover-id]');
  if (recover && !recover.disabled) return recoverTunnel(recover.dataset.recoverId, recover.dataset.revision);
  const recheck = event.target.closest('button[data-recheck-id]');
  if (recheck && !recheck.disabled) return recheckTunnel(recheck.dataset.recheckId, recheck.dataset.revision, true);
  const online = event.target.closest('button[data-presence-gateway]');
  if (online) return openPresence('online', online.dataset.presenceGateway);
  const settings = event.target.closest('button[data-tunnel-id]');
  if (settings) return void selectTunnel(settings.dataset.tunnelId, settings);
  const source = event.target.closest('button[data-source-id]');
  if (source) return openTunnelAccess(undefined, undefined, source.dataset.sourceId);
  const button = event.target.closest('button[data-access-id]');
  if (button) openTunnelAccess(button.dataset.accessId);
};
$('#access-cancel').onclick = () => closeModal($('#access-dialog'));
$('#customer-bulk-access').onclick = () => openTunnelAccess();
$('#gateway-bulk-access').onclick = () => openTunnelAccess(undefined, undefined, undefined, {addTunnels:!nodeRouting?.nodes.length});

function permissionImpact(result) {
  const wait = result.pending?.length || 0;
  if (result.disconnect_count !== 0) {
    return fill('accessImpact', {count:(result.changes?.length || 0) + wait, sessions:result.disconnect_count ?? '—'});
  }
  return fill('moveCount87',{now:result.changes?.length || 0,wait}) + (wait ? ' · ' + t('moveQueue87') : '');
}

function moveBadge(item, change, queued = true) {
  if (!queued && !change.cancel_pending) return;
  item.classList.add('move-pending');
  const tag = document.createElement('b');
  tag.textContent = queued
    ? t('movePending87') + (change.sessions > 0 ? ' · ' + t('tunnelSessionsCount') + ' ' + change.sessions : '')
    : t('moveRevoke87');
  item.append(tag);
}

function renderAccessChanges(result, policy) {
  const pending = result.pending || [];
  const changes = pending.concat(result.changes);
  $('#access-change-list').hidden = !changes.length;
  const impact = permissionImpact(result);
  $('#access-impact').textContent = [impact, t('nodeDeadline') + ' ' + dateText(result.expires_at,{timeStyle:'medium'}),
    result.unconfirmed?.length ? t('nodeUnconfirmed') : '', result.remote_pending ? t('nodeRemotePending') : '']
    .filter(Boolean).join(' · ');
  const accounts = new Map((cachedState?.users || []).map(user => [user.username,user]));
  $('#access-change-list').replaceChildren(...changes.map((change,index) => {
    const item = document.createElement('li');
    const name = document.createElement('strong');
    name.textContent = change.username;
    const account = accounts.get(change.username);
    const label = side => accessLabel({...account,tunnel:'',tunnels:change[side], tunnel_all:change[side + '_all']}, policy);
    const access = document.createElement('span');
    access.textContent = label('before') + ' → ' + label('after');
    item.append(name, access);
    moveBadge(item, change, index < pending.length);
    return item;
  }));
}

async function reviewServerMove(payload, view, policy, signal, isCurrent = () => $('#access-dialog').open) {
  const checkCurrent = () => {
    if (signal.aborted || !isCurrent() ||
        cachedState?.tunnel_policy?.revision !== payload.revision) throw new Error(t('node_changed'));
  };
  checkCurrent();
  const path = '/api/server-access';
  const now = payload.timing === 'now';
  const preview = await api(path,'POST',{...payload,preview:true},{signal});
  checkCurrent();
  if (!Array.isArray(preview.changes) || !Array.isArray(preview.blocked) ||
      !/^[0-9a-f]{72}$/.test(preview.preview_token) || !Number.isInteger(preview.expires_at) ||
      !Number.isInteger(preview.disconnect_count) || preview.disconnect_count < 0 ||
      (now ? (payload.members.length !== 1 || preview.pending?.length ||
        !Number.isInteger(preview.online_count) || preview.disconnect_count > preview.online_count)
        : preview.disconnect_count !== 0)) throw new Error(t('node_changed'));
  const nodes = new Map(view.nodes.map(n => [n.id,serverTargetLabel88('newNodeType88',nodeTitle(n))]));
  const gateways = new Map(policy.gateways.map(g => [g.id,serverTargetLabel88('newTunnelType88',gatewayLabel(g))]));
  function label(row, side) {
    if (row[side + '_general']) return t('generalRouteHeading');
    const nodeNames = row[side+'_node_all'] ? [t('nodeAll')] :
      row[side+'_nodes'].map(id => nodes.get(id) || id);
    const tunnels = row[side+'_tunnel_all'] ? [t('accessAll')] :
      row[side+'_tunnels'].map(id => gateways.get(id) || id);
    return [...nodeNames, ...tunnels].join(' · ');
  }
  const skipped = row => row.reason === 'online' ? t('tunnelSessionsCount') + ' · ' + row.sessions : t('moveUnavailable86');
  const pending = preview.pending || [];
  if (!preview.changes.length && !pending.length) {
    if (!preview.blocked.length) throw new Error(t('accessNoChanges'));
    throw new Error(t('moveSkipped86') + ' · ' + preview.blocked.length + '\n' +
      preview.blocked.map(row => row.username + ' — ' + skipped(row)).join('\n'));
  }
  const list = $('#access-change-list');
  const entry = (row, detail, blocked) => {
    const item = document.createElement('li'), name = document.createElement('strong');
    name.textContent = row.username;
    const summary = document.createElement('span');
    summary.textContent = detail;
    item.classList.toggle('move-skipped', blocked);
    item.append(name,summary);
    return item;
  };
  const backup = payload.mode === 'backup';
  if (backup) {
    const row = preview.changes[0];
    if (preview.changes.length !== 1 || pending.length || preview.blocked.length ||
        !row.backup || !row.expanded || row.username !== payload.members[0].username ||
        row.before_general || row.before_node_all || row.before_tunnel_all ||
        row.after_general || row.after_node_all || row.after_tunnel_all ||
        row.before_nodes.length + row.before_tunnels.length !== 1 ||
        row.after_nodes.length + row.after_tunnels.length !== 2 ||
        !['nodes','tunnels'].every(kind => JSON.stringify(payload[kind]) === JSON.stringify(row['after_'+kind]) &&
          row['before_'+kind].every((id,i) => id === payload[kind][i]))) throw new Error(t('node_changed'));
  }
  const transition = row => {
    if (!backup) return entry(row,label(row,'before')+' → '+label(row,'after'),false);
    const added = row.after_nodes.length > row.before_nodes.length ?
      nodes.get(row.after_nodes.at(-1)) : gateways.get(row.after_tunnels.at(-1));
    if (!added) throw new Error(t('node_changed'));
    return entry(row,fill('backupReview97',{primary:label(row,'before'),backup:added}),false);
  };
  list.replaceChildren(...preview.blocked.map(row => entry(row,t('moveSkipped86')+' · '+skipped(row),true)),
    ...pending.map(row => {
      const item = transition(row);
      moveBadge(item,row);
      return item;
    }), ...preview.changes.map(transition));
  list.hidden = false;
  list.scrollTop = 0;
  $('#access-last-text').hidden = true;
  const deadline = t('nodeDeadline') + ' ' + dateText(preview.expires_at,{timeStyle:'medium'});
  const review = $('#access-changes');
  const change = preview.changes[0];
  // Only the server can determine whether all previous grants survive.
  const expanded = (backup || payload.mode === 'access') && !now && preview.changes.length === 1 &&
    !pending.length && !preview.blocked.length && change.expanded === true;
  if (expanded) {
    const addsNode = (change.after_node_all && !change.before_node_all) ||
      change.after_nodes.some(id => !change.before_nodes.includes(id));
    $('#access-impact').textContent = t('accessNow91');
    const message = [t(backup ? 'backupEffect97' : 'accessKeep91'), addsNode && t('moveSync90'), deadline].filter(Boolean).join('\n');
    if (!await askAction({title:backup ? 'backupAsk97' : 'accessAddTitle91',
      approveLabel:backup ? 'backupAdd97' : 'accessAdd91',message,review})) return;
  } else {
    $('#access-impact').textContent = fill('moveImpact86', {move:preview.changes.length, wait:pending.length,
      skip:preview.blocked.length,live:preview.blocked.some(r => r.reason==='unknown') ? '≥ '+preview.online_count : preview.online_count});
    const message = [now ? t('moveRisk90') : t('moveHelp86'),
      now ? fill('moveLost90',{count:preview.disconnect_count}) : pending.length ? t('moveQueue87') : '',
      preview.remote_pending ? t('moveSync90') : '', deadline].filter(Boolean).join('\n');
    if (!await askAction({title:now ? 'moveNow90' : 'confirmAction',message,danger:now,review})) return;
  }
  checkCurrent();
  const result = await api(path,'POST',{...payload,preview:false,preview_token:preview.preview_token});
  return expanded ? {...result,expanded:result.applied === 1 && !result.queued} : result;
}

function openTunnelAccess(gatewayId, username, sourceId, preset = {}) {
  const dialog = $('#access-dialog');
  if (dialog.open) return;
  // Retain this snapshot for every write, including the original account identities.
  const policy = cachedState?.tunnel_policy;
  const source = policy?.gateways?.find(g => g.id === sourceId && g.managed);
  const users = (cachedState?.users || []).filter(member => !source || assignedIds(member).includes(source.id));
  if (sourceId !== undefined && (!source || !policy.hook_ready || users.length !== source.count)) {
    return toast(t('tunnel_changed'), true);
  }
  const group = policy?.gateways?.find(g => g.id === gatewayId);
  const user = users.find(member => member.username === username);
  const bulk = gatewayId === undefined && username === undefined;
  const singleMove = bulk && !source && preset.customer;
  if (singleMove && (!singleMove.profile_token || !policy?.hook_ready ||
      !users.some(item => item.username === singleMove.username && item.profile_token === singleMove.profile_token))) {
    return toast(t('deleteRefresh'),true);
  }
  if (!policy?.revision || (!bulk && !group && !user?.profile_token)) return toast(t('tunnel_changed'), true);
  const form = $('#access-form');
  const current = $('#access-default');
  const target = $('#access-target');
  const unlock = $('#access-disable');
  const submit = $('#access-submit');
  const error = $('#access-error');
  const mode = $('#access-mode');
  const sourceMode = $('#access-source-mode');
  const destination = $('#access-destination');
  const direct = $('#access-direct');
  const lastWarning = $('#access-last-text');
  const gates = $('#access-tunnels');
  const hint = $('#access-hint');
  const changed = $('#access-changes');
  const moveTarget = $('#move-target');
  const moveField = $('#move-target-field');
  const timing = $('#move-timing');
  const isMove = () => bulk && !source && mode.value.startsWith('move-');
  const lifetime = new AbortController();
  let nodeView, readingNodes;
  const destinations = new Map();
  function getNodeView() {
    if (!readingNodes) readingNodes = api('/api/nodes/access', 'GET', undefined, {signal:lifetime.signal})
      .then(data => {
        if (!data.revision || !Array.isArray(data.nodes)) throw new Error(t('node_changed'));
        const targets = [
          ...managedTunnels(policy).map(server => ({server, node:false})),
          ...data.nodes.filter(n => n.id !== 'local').map(server => ({server, node:true}))
        ];
        targets.sort((a,b) => byNewestServer90(a.server,b.server));
        for (const {server,node} of targets) {
          const value = node ? '@node:' + server.id : server.id;
          const name = node ? nodeTitle(server) : gatewayLabel(server);
          const label = serverTargetLabel88(node ? 'newNodeType88' : 'newTunnelType88', name, server.count)
            + (server.ready ? '' : ' · ' + t(node ? 'node_unavailable' : 'tunnel_unavailable'));
          destinations.set(value, {server,node,name,label});
        }
        nodeView = data;
        return data;
      }).catch(failure => { readingNodes = null; throw failure; });
    return readingNodes;
  }
  async function showServerTargets(value) {
    const one = value === 'move-server';
    gates.replaceChildren();
    gates.hidden = one;
    moveField.hidden = !one;
    const status = text => {
      if (one) moveTarget.replaceChildren(new Option(text, ''));
      else gates.textContent = text;
    };
    status(t('loading'));
    try {
      if (!nodeView) await getNodeView();
      if (lifetime.signal.aborted || mode.value !== value) return;
      if (cachedState?.tunnel_policy?.revision !== policy.revision) throw new Error(t('node_changed'));
      const presetId = preset.node ? '@node:' + preset.node : preset.tunnel;
      const initial = destinations.get(presetId)?.server.ready ? presetId : '';
      if (!destinations.size) return status(t('moveEmpty88'));
      if (one) {
        const available = [...destinations.values()].some(item => item.server.ready);
        status(t(available ? 'nodeChoose' : 'moveEmpty88'));
        for (const [id, item] of destinations) {
          const option = new Option(item.label, id);
          option.disabled = !item.server.ready;
          moveTarget.add(option);
        }
        moveTarget.value = initial;
        moveTarget.disabled = false;
      } else {
        gates.replaceChildren(...Array.from(destinations, ([id,item]) =>
          accessCheck(id, item.label, id === initial, !item.server.ready)));
        gates.scrollTop = 0;
      }
    } catch {
      if (lifetime.signal.aborted || mode.value !== value) return;
      status(t('node_changed'));
      error.textContent = t('node_changed');
      error.hidden = false;
    }
  }
  function resetMove() {
    $('#move-timing-field').hidden = timing.disabled = true;
    timing.value = 'wait';
    hint.classList.remove('notice','warning');
    moveField.hidden = moveTarget.disabled = true;
    moveTarget.replaceChildren();
    $('#access-reconnect').hidden = false;
  }
  resetMove();
  const multi = user && (user.tunnel_all || assignedIds(user).length > 1);
  const advanced = () => bulk || (!group && (multi || target.value === '@multi' || target.value === '@all'));
  let warning = '', lastCount = 0;
  form.reset();
  $('#access-source').hidden = !source;
  $('#access-filter').closest('label').hidden = Boolean(source);
  direct.hidden = $('#access-wildcard-warning').hidden = true;
  destination.disabled = true;
  destination.required = false;
  submit.textContent = t('save');
  gates.hidden = hint.hidden = changed.hidden = error.hidden = true;
  $('#access-group').hidden = Boolean(user || singleMove);
  $('#access-customer').hidden = !user;
  $('#access-mode-field').hidden = !bulk || Boolean(source);
  $('#access-move-hint').hidden = current.closest('label').hidden = !group;
  function accessWarning(revocation) {
    $('#access-reconnect').textContent = t(revocation ? 'tunnelReconnect' : 'moveQueue87');
  }
  accessWarning(false);
  function clearError() {
    error.hidden = true;
  }
  async function approve(path, payload) {
    // All previews are read-only. Only the exact request reviewed here may be committed.
    const preview = await api(path, 'POST', {...payload, preview:true});
    if (!Array.isArray(preview.changes) || !/^[0-9a-f]{72}$/.test(preview.preview_token)
        || !Number.isInteger(preview.expires_at) || cachedState?.tunnel_policy?.revision !== policy.revision) {
      throw new Error(t('tunnel_changed'));
    }
    if (!preview.changes.length && !preview.pending?.length && !group) throw new Error(t('accessNoChanges'));
    if (!dialog.open) return;
    renderAccessChanges(preview, policy);
    lastWarning.hidden = !lastCount;
    lastWarning.textContent = lastCount ? fill('sourceLast',{count:lastCount}) : '';
    const message = [warning, !hint.hidden && hint.textContent,
      source && !$('#access-wildcard-warning').hidden && $('#access-wildcard-warning').textContent]
      .filter(Boolean).join('\n');
    if (!await askAction({title:'confirmAction', message, review:changed, danger:Boolean(lastCount)}) || !dialog.open) return;
    if (cachedState?.tunnel_policy?.revision !== policy.revision) throw new Error(t('tunnel_changed'));
    return preview.preview_token;
  }
  const existing = new Set(group ? users.filter(member => assignedIds(member).includes(group.id)) : []);
  const additions = new Set();
  if (singleMove) {
    additions.add(singleMove);
    $('#access-title').textContent = t('moveCustomer87') + ' · ' + singleMove.username;
  } else if (group || bulk) {
    if (group && (existing.size !== group.count || [...existing].some(member => !member.profile_token))) {
      return toast(t('tunnel_changed'), true);
    }
    $('#access-title').textContent = source ? gatewayLabel(source) : bulk ? t('accessBulk') : gatewayLabel(group);
    current.checked = !bulk && group.id === policy.default;
    current.disabled = !group?.ready && !current.checked;
    const list = $('#access-members');
    const filter = $('#access-filter');
    const search = $('#access-search');
    const status = $('#access-status');
    const expand = $('#access-expand');
    status.replaceChildren(...Array.from($('#customer-filter').options, option => new Option(option.textContent,option.value)));
    status.value = 'all';
    expand.hidden = true;
    filter.replaceChildren();
    tunnelFilterOptions(filter, accessGates(policy));
    let scope = users;
    if (bulk && !source && document.body.dataset.view === 'customers') {
      filter.value = $('#tunnel-filter').value;
      search.value = $('#customer-search').value;
      status.value = $('#customer-filter').value;
      // Editing the search inside a filtered selection must never silently widen it.
      scope = visibleCustomers(users);
      expand.hidden = scope.length === users.length;
      expand.textContent = fill('accessExpand',{count:users.length});
    }
    if (source) {
      filter.value = '';
      const targets = managedTunnels(policy).filter(g => g.id !== source.id && g.ready);
      destination.replaceChildren(new Option(t('sourceChoose'), ''),
        ...targets.map(g => new Option(gatewayLabel(g),g.id)));
      sourceMode.value = targets.length ? 'transfer' : 'detach';
      sourceMode.querySelector('[value=transfer]').disabled = !targets.length;
      $('#access-source-hint').textContent = t(targets.length ? 'sourceKeep' : 'sourceNone') +
        (users.some(m => m.tunnel_all) && policy.gateways.some(g => g.id !== source.id && g.eligible)
          ? ' ' + t('sourceDeleteHint') : '');
      destination.onchange = clearError;
    }
    const refresh = () => {
      clearError();
      const count = existing.size + additions.size;
      $('#access-count').textContent = fill(bulk ? 'accessSelected' : 'tunnelCount', {count});
      $('#access-preview').hidden = bulk || !additions.size;
      $('#access-clear').disabled = !additions.size;
      unlock.hidden = bulk || !group.managed || additions.size > 0 || [...existing].some(member => !member.tunnel_all);
      if (source) {
        const detach = sourceMode.value === 'detach';
        accessWarning(detach);
        const selected = [...additions];
        lastCount = detach ? selected.filter(m => assignedIds(m).length === 1 && !selectedNodeLabels(m)).length : 0;
        const wildcards = selected.filter(m => m.tunnel_all).length;
        $('#access-destination-field').hidden = destination.disabled = detach;
        destination.required = !detach;
        $('#access-wildcard-warning').hidden = !wildcards;
        $('#access-wildcard-warning').textContent = fill('sourceWild', {count:wildcards});
      }
      if (bulk) return;
      $('#access-preview-count').textContent = fill('tunnelPreview', {count:additions.size});
      $('#access-preview-list').textContent = Array.from(additions, member => member.username).join(', ');
      const warnings = [];
      if (!group.managed) warnings.push(t('tunnelProtectWarning'));
      if (additions.size) {
        const sources = new Map();
        for (const member of additions) {
          const label = accessLabel(member, policy);
          sources.set(label,(sources.get(label) || 0) + 1);
        }
        if ([...additions].some(m => m.tunnel_all || assignedIds(m).length > 1)) warnings.push(t('accessMoveOnly'));
        warnings.push(t('tunnelTransfer'), ...Array.from(sources, ([source,n]) => `${source} → ${gatewayLabel(group)} · ${n}`));
      }
      warning = additions.size ? warnings.join('\n') : [gatewayLabel(group),...warnings].join('\n');
    };
    const draw = () => {
      const query = search.value.trim().toLowerCase();
      const candidates = existing.size ? [...existing,...scope.filter(member => !existing.has(member))] : scope;
      const matches = matchingCustomers(candidates, search.value, status.value, filter.value);
      $('#access-empty').hidden = matches.length > 0;
      const available = matches.filter(member => !existing.has(member) && member.profile_token && (bulk || group.ready));
      $('#access-select').textContent = t(source && !query && status.value === 'all' ? 'sourceAll' : 'tunnelSelectShown') + ' · ' + available.length;
      $('#access-select').disabled = !available.length;
      if (source) {
        const explicit = available.filter(m => !m.tunnel_all);
        direct.hidden = !explicit.length || !users.some(m => m.tunnel_all);
        direct.textContent = t('sourceDirect') + ' · ' + explicit.length;
        direct.onclick = () => {
          additions.clear();
          explicit.forEach(member => additions.add(member));
          refresh();
          draw();
        };
      }
      $('#access-select').onclick = () => {
        available.forEach(member => additions.add(member));
        refresh();
        draw();
      };
      list.replaceChildren(...matches.map(member => {
        const row = document.createElement('label');
        row.className = 'access-check';
        const input = document.createElement('input');
        input.type = 'checkbox';
        input.checked = existing.has(member) || additions.has(member);
        input.disabled = existing.has(member) || !member.profile_token || (!bulk && !group.ready);
        input.onchange = () => {
          if (input.checked) additions.add(member); else additions.delete(member);
          refresh();
        };
        const text = document.createElement('span');
        text.textContent = member.username;
        if (member.note) {
          const note = document.createElement('small');
          note.textContent = member.note;
          text.append(note);
        }
        const source = document.createElement('small');
        source.textContent = [accessLabel(member, policy),
          (member.tunnel_all || assignedIds(member).length) ? selectedNodeLabels(member) : ''].filter(Boolean).join(' · ');
        text.append(source);
        if (member.pending_move) {
          const pending = document.createElement('small');
          pending.className = 'move-flag';
          pending.textContent = pendingMoveLabel(member.pending_move);
          text.append(pending);
        }
        row.append(input, text);
        return row;
      }));
      list.scrollTop = 0;
    };
    $('#access-clear').onclick = () => {
      additions.clear();
      refresh();
      draw();
    };
    expand.onclick = () => {
      scope = users;
      search.value = filter.value = '';
      status.value = 'all';
      expand.hidden = true;
      refresh();
      draw();
    };
    search.oninput = filter.onchange = status.onchange = draw;
    current.onchange = refresh;
    if (source) sourceMode.onchange = refresh;
    refresh();
    draw();
  }
  if ((bulk && !source) || user) {
    // Keep an existing customer's primary and fallback order when editing the set.
    const currentIds = user ? assignedIds(user) : [];
    const managed = managedTunnels(policy);
    const order = gate => currentIds.includes(gate.id) ? currentIds.indexOf(gate.id) : currentIds.length;
    if (currentIds.length) managed.sort((a, b) => order(a) - order(b));
    const eligible = policy.gateways.some(g => g.eligible);
    for (const option of mode.options) {
      option.hidden = Boolean(singleMove && !option.value.startsWith('move-'));
      option.disabled = option.hidden || (option.value === 'all' ? !eligible
        : ['add','selected'].includes(option.value) && !managed.length);
    }
    mode.value = preset.addTunnels && managed.length ? 'add' : 'move-server';
    if (user) {
      $('#access-title').textContent = user.username;
      tunnelTargetOptions(target, policy, user.tunnel_all ? '@all' : multi ? '@multi' : user.tunnel || '', true);
      if (selectedNodeLabels(user)) target.options[0].textContent = t('nodeNoTunnel');
    }
    function chooseAccess() {
      clearError();
      warning = '';
      const value = bulk ? mode.value : target.value;
      resetMove();
      if (isMove()) {
        $('#access-reconnect').hidden = true;
        hint.hidden = false;
        if (singleMove) {
          $('#move-timing-field').hidden = timing.disabled = false;
          timing.onchange = () => {
            clearError();
            const now = timing.value === 'now';
            hint.classList.toggle('notice', now);
            hint.classList.toggle('warning', now);
            hint.textContent = t(now ? 'moveRisk90' : 'waitHint90');
          };
          timing.onchange();
        } else hint.textContent = t('moveHelp86') + ' ' + t('moveQueue87');
        void showServerTargets(value);
        return;
      }
      const revoke = bulk && value === 'remove';
      accessWarning(revoke);
      gates.hidden = bulk ? ['general','all'].includes(value) : value !== '@multi';
      if (!gates.hidden) tunnelChecks(gates, revoke ? accessGates(policy) : managed, currentIds, revoke);
      const explain = value === '@all' || value === 'all' ? 'accessAllHint' : revoke ? 'accessRemoveHint'
        : multi && value !== '@multi' ? 'accessMoveOnly' : '';
      hint.hidden = !explain;
      hint.textContent = explain ? t(explain) : '';
      if (advanced()) return;
      warning = target.value ? t('tunnelTransfer') : selectedNodeLabels(user) || t('tunnelReleaseWarning');
    }
    gates.onchange = moveTarget.onchange = clearError;
    target.onchange = mode.onchange = chooseAccess;
    chooseAccess();
  }
  async function save(managed) {
    if (submit.disabled) return;
    const revision = policy.revision;
    const previousDefault = policy.default === group?.id ? '' : policy.default;
    const memberRef = member => ({username:member.username, expected_profile:member.profile_token});
    const controls = Array.from(form.elements).filter(field => !field.disabled);
    controls.forEach(field => { field.disabled = true; });
    setBusy(submit, true);
    error.hidden = true;
    try {
      const useAccess = advanced();
      let path, payload;
      if (singleMove && !isMove()) throw new Error(t('node_changed'));
      if (isMove()) {
        const members = Array.from(additions, memberRef);
        if (!members.length) throw new Error(t('accessPickMember'));
        const one = mode.value === 'move-server';
        const ids = one ? [moveTarget.value].filter(Boolean) : checkedGates(gates);
        if (!ids.length) throw new Error(t(one ? 'nodeChoose' : 'movePick91'));
        const selected = ids.map(id => destinations.get(id));
        if (!nodeView || selected.some(item => !item?.server.ready)) throw new Error(t('node_changed'));
        const nodes = selected.filter(item => item.node).map(item => item.server.id);
        const tunnels = selected.filter(item => !item.node).map(item => item.server.id);
        const moveMode = !nodes.length ? 'tunnels' : selected.length === 1 ? 'node' : 'servers';
        const result = await reviewServerMove({members, mode:moveMode,
          ...(singleMove && timing.value === 'now' ? {timing:'now'} : {}),
          nodes, tunnels, revision, node_revision:nodeView.revision}, nodeView, policy, lifetime.signal);
        if (!result) return;
        const names = selected.map(item => item.name);
        if (!lifetime.signal.aborted) await closeModal(dialog);
        toast([names.join(', '), fill('moved86',{count:result.applied, wait:result.queued || 0}),
          result.remote_pending ? t('moveSync90') : '', result.sessions_pending ? t('tunnelSessionsPending') : '']
          .filter(Boolean).join(' · '), Boolean(result.sessions_pending));
        await load();
        if (nodesVisible()) void loadNodes();
        return;
      } else if (useAccess) {
        const action = source ? sourceMode.value : bulk ? mode.value : target.value === '@all' ? 'all' : target.value ? 'selected' : 'general';
        const members = bulk ? Array.from(additions, memberRef) : [memberRef(user)];
        const tunnels = source ? (action === 'transfer' ? [source.id, destination.value] : [source.id])
          : !gates.hidden ? checkedGates(gates) : action === 'selected' ? [target.value] : [];
        if (!members.length) throw new Error(t('accessPickMember'));
        if (!gates.hidden && !tunnels.length) throw new Error(t('accessPick'));
        path = '/api/tunnel-access';
        payload = {mode:action, members, tunnels, revision};
        // The confirmation spells out the fallback to general access when detaching the last grant.
        if (source) payload.general_if_last = action === 'detach' && lastCount > 0;
      } else {
        path = group ? '/api/tunnel-policy' : '/api/users/' + encodeURIComponent(username) + '/tunnel';
        payload = group ? {
          gateway:group.id, managed, revision,
          default:managed && current.checked ? group.id : previousDefault,
          members:managed ? [...existing,...additions].map(memberRef) : [],
        } : {tunnel:target.value, expected_profile:user.profile_token, revision};
      }
      if (cachedState?.tunnel_policy?.revision !== revision) throw new Error(t('tunnel_changed'));
      if (useAccess || user || (managed && group && (!group.managed || additions.size))) {
        const token = await approve(path, payload);
        if (!token) return;
        payload.preview_token = token;
        if (useAccess) payload.preview = false;
      }
      const result = await api(path, 'POST', payload);
      await closeModal(dialog);
      if (result?.queued) toast(fill('moveQueued87',{count:result.queued}));
      else if (result?.sessions_pending === true) toast(t('tunnelSessionsPending'), true);
      else toast(t(group || bulk ? 'tunnelListSaved' : 'tunnelMoved'));
      await load();
      if (source && tunnel?.domain === source.id) renderTunnel();
      if (group || bulk) void loadNodes();
    } catch (failure) {
      if (lifetime.signal.aborted) return;
      error.textContent = bulk && failure.code === 'tunnel_required' ? t('accessLast') : failure.message;
      error.hidden = false;
    } finally {
      controls.forEach(field => { field.disabled = false; });
      setBusy(submit, false);
    }
  }
  unlock.onclick = async () => {
    if (!group?.managed || [...existing].some(member => !member.tunnel_all) || additions.size) return;
    if (await askAction({title:'tunnelUnprotect',message:group.domain + ' · ' + t('tunnelOpenWarning'),danger:true})) await save(false);
  };
  form.onsubmit = event => {
    event.preventDefault();
    if (user && !advanced() && target.value === (user.tunnel || '')) return void closeModal(dialog);
    void save(true);
  };
  dialog.addEventListener('close', () => {
    lifetime.abort();
    timing.onchange = moveTarget.onchange = null;
    resetMove();
    $('#access-members').replaceChildren();
    $('#access-change-list').replaceChildren();
    gates.replaceChildren();
    gates.onchange = mode.onchange = null;
    current.onchange = $('#access-expand').onclick = $('#access-status').onchange = null;
    destination.onchange = sourceMode.onchange = direct.onclick = null;
    destination.replaceChildren();
    $('#access-select').onclick = $('#access-clear').onclick = null;
    $('#access-preview').open = false;
    form.onsubmit = target.onchange = unlock.onclick = $('#access-search').oninput = $('#access-filter').onchange = null;
  }, {once:true});
  dialog.showModal();
}

// Operator actions use separate dialogs. A periodic refresh must never
// overwrite a form in progress, an enrollment code or a reviewed ACL.
const nodeLabels = {ready:'nodeReady', pending:'nodePending', offline:'nodeOffline', waiting:'nodeWaiting',
  certificate:'nodeCertificate', vpn:'nodeVpn', syncing:'nodeSyncing', expired:'nodeExpired'};
const nodeStatusText = key => t(Object.hasOwn(nodeLabels, key) ? nodeLabels[key] : 'unknown');
const nodeRequestPath = (id, operation) => `/api/nodes/${encodeURIComponent(id)}/${operation}`;
const registeredNode = id => nodeRouting?.nodes?.find(item => item.id === id);
const nodeTitle = node => node.id === 'local' ? t('tunnelLocal') :
  [...new Set([node.name, node.host].filter(Boolean))].join(' · ') || node.id;
const aligningEngine = n => ['queued','waiting','running'].includes(n.engine_sync?.phase);
// The panel clock decides when a pending address or VPS change expires.
const activeNodeChange = n => Boolean(n.change && n.change.status !== 'expired');
const nodeEligible = (n, latest) => n.status !== 'pending' && n.status !== 'offline' &&
  !['queued','running','verifying'].includes(n.update?.phase) && !activeNodeChange(n) && !aligningEngine(n) && isNodeUpdateAvailable(n.version, latest);

function sameNodeUpdateTarget(before, current, version) {
  return before && current && current.node_revision === before.node_revision &&
    current.host === before.host && current.port === before.port && current.ip === before.ip &&
    current.version === before.version && updateInfo?.latest === version && nodeEligible(current, version);
}

function nodeError(dialog, message = '') {
  const box = dialog.querySelector('.modal-error');
  box.hidden = !message;
  box.textContent = message;
  if (message) box.scrollIntoView({block:'nearest'});
}
function nodeDialogLock(dialog, busy) {
  const submit = dialog.querySelector('[type=submit]');
  setBusy(submit, busy);
  dialog.querySelector('[data-close]').disabled = busy;
  dialog.toggleAttribute('data-busy', busy);
  if (busy) nodeError(dialog);
}
for (const dialog of document.querySelectorAll('.node-modal')) {
  dialog.querySelector('[data-close]').onclick = () => closeModal(dialog);
}

function conversionInfo(source, item) {
  if (!item) return null;
  if (source === 'gateway') {
    const editor = cachedState?.tunnel_editors?.[item.id];
    if (!item.ready || !item.domain || editor?.mode !== 'automatic' || editor.applied?.domain !== item.domain ||
        editor.replacement_ip || editor.removing) return null;
    return {host:item.domain, name:gatewayLabel(item), revision:editor.registration, title:'convertToNode89', target:'node'};
  }
  if (!item.host || item.port !== 443 || item.status !== 'ready' || item.maintenance || activeNodeChange(item) ||
      aligningEngine(item) || ['queued','running','verifying'].includes(item.update?.phase)) return null;
  return {host:item.host, name:nodeTitle(item), revision:item.node_revision, title:'convertToGateway89', target:'gateway'};
}

function conversionButton(source, item) {
  const info = conversionInfo(source, item);
  if (!info) return '';
  return `<button type="button" class="button ghost convert-role" data-convert-${source}="${escapeHtml(item.id)}"
    aria-haspopup="dialog" aria-controls="server-convert" aria-label="${escapeHtml(t(info.title) + ' · ' + info.name)}">${escapeHtml(t(info.title))}</button>`;
}

function openServerConversion(source, id) {
  const dialog = $('#server-convert');
  if (dialog.open) return;
  const current = () => conversionInfo(source, source === 'node' ? registeredNode(id) :
    cachedState?.tunnel_policy?.gateways?.find(row => row.id === id));
  const info = current();
  if (!info) return toast(t('conversion_changed'), true);
  const form = dialog.querySelector('form'), submit = form.querySelector('[type=submit]');
  const install = $('#conversion-install'), code = $('#conversion-code'), result = $('#conversion-result');
  const copyCommand = $('#conversion-copy-command'), copyCode = $('#conversion-copy-code');
  $('#conversion-title').textContent = t(info.title);
  $('#conversion-source').textContent = info.name + ':443';
  nodeError(dialog);
  let expires = 0, timer;
  function clearCode() {
    clearTimeout(timer);
    code.value = result.textContent = $('#conversion-deadline').textContent = '';
    install.hidden = true;
    submit.hidden = false;
  }
  function expire() {
    clearCode();
    nodeError(dialog, t('conversionExpired89'));
  }
  clearCode();
  form.onsubmit = async event => {
    event.preventDefault();
    if (submit.hidden || submit.disabled || dialog.classList.contains('is-closing')) return;
    const latest = current();
    if (!latest || latest.host !== info.host || latest.name !== info.name || latest.revision !== info.revision) {
      return nodeError(dialog, t('conversion_changed'));
    }
    if (!/^\d+\.\d+\.\d+$/.test(shownVersion) || location.protocol !== 'https:' || !/^[a-z0-9.:[\]-]+$/i.test(location.host)) {
      return nodeError(dialog, t('conversion_unavailable'));
    }
    nodeDialogLock(dialog, true);
    try {
      const data = await api('/api/servers/conversion-code', 'POST', {source,id,host:info.host});
      if (!dialog.open) return;
      if (data?.host !== info.host || data.port !== 443 || data.source !== source || data.target !== info.target ||
          !/^R1-[A-Za-z0-9_-]{43}$/.test(data.code) || !Number.isSafeInteger(data.expires_at)) {
        return nodeError(dialog, t('conversion_changed'));
      }
      expires = data.expires_at * 1000;
      const remaining = expires - Date.now() - serverOffset * 1000;
      if (remaining <= 0) return expire();
      timer = setTimeout(expire, remaining);
      $('#conversion-deadline').textContent = t('nodeDeadline') + ' ' + dateText(data.expires_at,{dateStyle:'short',timeStyle:'short'});
      code.value = data.code;
      submit.hidden = true;
      install.hidden = false;
      copyCommand.focus();
    } catch (error) {
      nodeError(dialog, error.message);
    } finally { nodeDialogLock(dialog, false); }
  };
  // Keep the secret out of the installer command, logs, URLs and HTML attributes.
  async function copy(credential) {
    if (!code.value || Date.now() + serverOffset * 1000 >= expires) return expire();
    const command = installerCommand(`--${info.target} '${location.origin}'`);
    nodeError(dialog);
    result.textContent = '';
    try {
      await copyText(credential ? code.value : command);
      if (code.value) result.textContent = t(credential ? 'conversionCopied89' : 'tunnelInstallerCopied');
    } catch {
      if (!credential) return askAction({title:'nodeCopyCommand', message:t('clipboardUnavailable'), confirmLabel:'done', copy:command});
      code.select();
      nodeError(dialog, t('clipboardUnavailable'));
    }
  }
  copyCommand.onclick = () => copy(false);
  copyCode.onclick = () => copy(true);
  dialog.addEventListener('close', () => {
    clearCode();
    copyCommand.onclick = copyCode.onclick = form.onsubmit = null;
    window.removeEventListener('pagehide', clearCode);
  }, {once:true});
  window.addEventListener('pagehide', clearCode);
  dialog.showModal();
}

function nodeChecks(box, nodes, selected = []) {
  box.replaceChildren(...nodes.map(node => {
    const row = document.createElement('label');
    row.className = 'access-check';
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.value = node.id;
    input.checked = selected.includes(node.id);
    input.disabled = !node.ready && !input.checked;
    const label = document.createElement('span');
    label.textContent = nodeTitle(node) + (node.ready ? '' : ' · ' + t('unavailable'));
    row.append(input, label);
    return row;
  }));
}
function selectedNodeLabels(user) {
  if (user.node_all) return t('nodeAll');
  return (user.nodes || []).map((id,i) => id === 'local' ? t('tunnelLocal') :
    user.node_names?.[i] || registeredNode(id)?.name || id).join(' · ');
}
// A poll started before a write can paint an older card. Queue a new read
// after that poll regardless of which request returned first.
async function reloadAfterNodeWrite() {
  if (nodeRequest) await nodeRequest.catch(() => {});
  if (nodesVisible()) await loadNodes();
}

function nodeRemovalReview(node) {
  const pending = node.status === 'pending';
  const counts = [node.telemetry?.sessions, node.reported_sessions].filter(Number.isSafeInteger);
  const sessions = counts.length ? Math.max(...counts) : pending ? 0 : '—';
  const impact = fill('nodeRemoveCounts',{count:node.count ?? '—',sessions,exits:node.exit_count ?? '—'});
  const blocked = node.exit_count ? 'nodeClearExit'
    : node.count || node.route_reserved || [nodeRouting.active,nodeRouting.standby].includes(node.id) ? 'node_in_use'
    : node.online || sessions > 0 ? 'nodeWaitSessions'
    : sessions === '—' && node.status !== 'offline' ? 'nodeUnconfirmed'
    : activeNodeChange(node) || aligningEngine(node) || ['queued','running','verifying'].includes(node.update?.phase) ? 'node_setup_busy'
    : !node.node_revision ? 'node_setup_stale' : '';
  return {impact,blocked};
}

async function removeReviewedNode(node, button, dialog = null) {
  const {impact,blocked} = nodeRemovalReview(node);
  if (blocked || nodeMutation || button.disabled) return;
  const message = fill('nodeConfirmRemove',{name:node.name}) + '\n' + node.host + ':' + node.port + '\n' + impact +
    (node.status !== 'pending' && node.telemetry?.sessions == null && node.reported_sessions == null
      ? '\n' + t('nodeUnconfirmed') : '');
  if (!await askAction({title:'confirmAction', message, danger:true}) || (dialog && !dialog.open)) return;
  const current = registeredNode(node.id);
  if (!current || current.node_revision !== node.node_revision || nodeRemovalReview(current).blocked) {
    return dialog ? nodeError(dialog,t('node_setup_stale')) : toast(t('node_setup_stale'),true);
  }
  if (dialog) nodeDialogLock(dialog,true);
  try {
    await updateNodes(button, async () => {
      try {
        await api('/api/nodes/' + encodeURIComponent(node.id), 'DELETE', {node_revision:node.node_revision});
        if (dialog) await closeModal(dialog);
        toast(t('nodeRemoved'));
      } catch (error) {
        if (dialog) nodeError(dialog,error.message);
        else throw error;
      }
    });
  } finally { if (dialog) nodeDialogLock(dialog,false); }
}

function openNodeSettings(node) {
  const dialog = $('#node-options');
  const form = dialog.querySelector('form');
  $('#node-options-address').textContent = [node.host + ':' + node.port, node.ip].filter(Boolean).join(' · ');
  form.elements.name.value = node.name;
  form.elements.pinned.checked = Boolean(node.pinned);
  form.elements.maintenance.checked = Boolean(node.maintenance);
  form.elements.maintenance.disabled = node.status === 'pending';
  nodeError(dialog);
  const {impact,blocked} = nodeRemovalReview(node);
  $('#node-remove-impact').textContent = impact;
  $('#node-block-reason').hidden = !blocked;
  $('#node-block-reason').textContent = blocked ? t(blocked) : '';
  const remove = $('#node-remove-checked');
  remove.disabled = Boolean(blocked);
  const continuing = Boolean(node.change) || node.status === 'pending';
  $('#node-address-options').hidden = continuing;
  $('#node-continue-setup').hidden = !continuing;
  function edits() {
    return form.elements.name.value.trim() !== node.name ||
      ['pinned','maintenance'].some(key => form.elements[key].checked !== Boolean(node[key]));
  }
  function mayLeave() {
    if (dialog.hasAttribute('data-busy') || dialog.classList.contains('is-closing')) return false;
    if (edits()) { nodeError(dialog, t('nodeSaveFirst')); return false; }
    return true;
  }
  remove.onclick = () => { if (mayLeave()) void removeReviewedNode(node,remove,dialog); };
  for (const [id, scope] of [['node-edit-ip','ip'],['node-edit-domain','domain'],['node-new-vps','replace'],['node-continue-setup','']]) {
    $('#'+id).onclick = async () => {
      if (!mayLeave()) return;
      const current = registeredNode(node.id);
      if (!current || !node.node_revision || current.node_revision !== node.node_revision) return nodeError(dialog,t('node_setup_stale'));
      await closeModal(dialog);
      openNodeSetup(current,scope);
    };
  }
  form.onsubmit = async event => {
    event.preventDefault();
    if (dialog.hasAttribute('data-busy')) return;
    const body = {};
    if (form.elements.name.value.trim() !== node.name) body.name = form.elements.name.value.trim();
    for (const field of ['pinned','maintenance']) {
      if (form.elements[field].checked !== Boolean(node[field])) body[field] = form.elements[field].checked;
    }
    if (!Object.keys(body).length) return closeModal(dialog);
    nodeDialogLock(dialog,true);
    try {
      await api(nodeRequestPath(node.id,'settings'),'POST',{...body,node_revision:node.node_revision});
      await closeModal(dialog);
      toast(t('serversSaved'));
      await reloadAfterNodeWrite();
    } catch (error) { nodeError(dialog,error.message); }
    finally { nodeDialogLock(dialog,false); }
  };
  dialog.showModal();
}

$('#profile-balance').onchange = async event => {
  const check = event.currentTarget;
  const enabled = check.checked;
  check.checked = !enabled;
  if (!await askAction({title:'profileBalance', message:enabled
    ? t('profileBalanceHelp') + ' ' + t('profileBalanceOn') : t('profileBalanceOff')})) return;
  await updateNodes(check, async () => {
    const saved = await api('/api/nodes/profile-balance','POST',{enabled});
    nodeRouting.profile_balance = check.checked = saved.enabled === true;
    toast(t('serversSaved'));
  });
};

$('#node-auto').onchange = async event => {
  const check = event.currentTarget;
  const enabled = check.checked;
  check.checked = !enabled;
  const {routing_revision} = nodeRouting;
  const primary = registeredNode(nodeRouting.active), backup = registeredNode(nodeRouting.standby);
  if (enabled && (!primary || !backup || primary === backup ||
      [primary,backup].some(n => n.status !== 'ready' || n.maintenance || n.private || n.route_blocked || activeNodeChange(n)))) {
    return toast(t('node_failover_required'),true);
  }
  if (!await askAction({title:'nodeAutomatic', message:enabled
    ? fill('nodeAutoHint',{from:nodeTitle(primary),to:nodeTitle(backup)}) + ' ' + t('nodeAutoOnce') : t('nodeAutoOff')})) return;
  if (enabled && (nodeRouting.active !== primary.id || nodeRouting.standby !== backup.id)) return toast(t('node_changed'),true);
  await updateNodes(check, async () => {
    await api('/api/nodes/failover','POST',{enabled, routing_revision});
    toast(t('serversSaved'));
  });
};

$('#node-batch-open').onclick = () => {
  const dialog = $('#node-batch');
  const form = dialog.querySelector('form');
  const version = updateInfo?.latest;
  const list = $('#node-batch-list'), all = $('#node-batch-all');
  const choices = nodeRouting.nodes.filter(n => nodeEligible(n,version));
  if (!choices.length) return toast(t('nodeUpdateNoRelease'),true);
  nodeError(dialog);
  $('#node-batch-version').textContent = fill('nodeUpdateAvailable',{version});
  $('#node-batch-result').hidden = form.querySelector('[type=submit]').hidden = true;
  nodeChecks(list, choices.map(n => ({...n,ready:true})));
  all.checked = all.disabled = all.indeterminate = false;
  all.onchange = () => {
    for (const box of list.querySelectorAll('input:not(:disabled)')) box.checked = all.checked;
    list.onchange();
  };
  list.onchange = () => {
    const checked = list.querySelectorAll('input:checked:not(:disabled)').length;
    all.checked = checked === list.querySelectorAll('input:not(:disabled)').length;
    all.indeterminate = checked > 0 && !all.checked;
    form.querySelector('[type=submit]').hidden = !checked;
  };
  form.onsubmit = async event => {
    event.preventDefault();
    if (dialog.hasAttribute('data-busy')) return;
    const targets = [...list.querySelectorAll('input:checked:not(:disabled)')];
    if (!targets.length || !await askAction({title:'nodeBatch',confirmLabel:'nodeUpdate',
        message:fill('nodeBatchConfirm',{count:targets.length,version})})) return;
    nodeDialogLock(dialog,true);
    all.disabled = true;
    const summary = $('#node-batch-result');
    summary.hidden = false;
    summary.textContent = t('loading');
    let done = 0;
    try {
      for (const input of targets) {
        const label = input.nextElementSibling;
        try {
          const before = choices.find(n => n.id === input.value);
          const current = registeredNode(input.value);
          if (!sameNodeUpdateTarget(before, current, version)) throw new Error(t('node_changed'));
          const job = await api(nodeRequestPath(input.value,'update'),'POST',{version, node_revision:before.node_revision});
          input.disabled = true;
          label.textContent = nodeTitle(choices.find(n => n.id === input.value)) + ' · ' +
            t(job.phase === 'running' ? 'nodeUpdateRunning' : 'nodeUpdateQueued');
          done++;
        } catch (error) {
          input.checked = false;
          label.textContent = nodeTitle(choices.find(n => n.id === input.value)) + ' · ' + error.message;
        }
      }
      summary.textContent = t('nodeUpdateQueued') + ' · ' + done + ' / ' + targets.length;
      await reloadAfterNodeWrite();
    } finally {
      nodeDialogLock(dialog,false);
      all.disabled = !list.querySelector('input:not(:disabled)');
      list.onchange();
    }
  };
  dialog.showModal();
};

// Only the short-lived enrollment code stays in this dialog's closure.
// The shell command never contains the code or long-lived agent credentials.
let renderNodeSetup = null;
function openNodeSetup(original, scope = '') {
  const dialog = $('#node-install');
  if (dialog.open) return;
  const form = dialog.querySelector('form');
  const fields = form.elements;
  const submit = $('#node-install-submit'), cancel = $('#node-install-cancel');
  const immediate = $('#node-install-immediate');
  const copyCode = $('#node-copy-code'), copyCommand = $('#node-copy-command');
  const retryGuide = $('#node-retry-guide'), copyRetry = $('#node-copy-retry'), renew = $('#node-renew-replace');
  const result = $('#node-copy-result');
  const status = $('#node-install-status');
  const pending = original.status === 'pending';
  let code = '', timer, command, retryCommand, action;
  let change = original.change;
  let reviewKey, reviewVersion = 0, waiting = null;
  function replacementRevision(c) {
    return !pending && c?.action === 'replace' && c.status === 'ready' &&
      typeof c.replacement_revision === 'string' && /^[a-f0-9]{64}$/.test(c.replacement_revision)
      ? c.replacement_revision : '';
  }
  function offlineRevision(node) {
    const c = node?.change;
    return node?.status === 'offline' && c?.action === 'replace' && c.status === 'ready' &&
      typeof c.offline_revision === 'string' && /^[a-f0-9]{64}$/.test(c.offline_revision)
      ? c.offline_revision : '';
  }
  function reviewTarget(node) {
    const c = node?.change;
    // Session counts and heartbeats can change without changing the reviewed VPS pair.
    const revision = replacementRevision(c);
    return JSON.stringify([node?.id,node?.port,c?.id,c?.action,c?.host,c?.ip,c?.status,c?.expires_at,
      revision ? [revision,node.name,node.host,node.ip,node.node_revision] : offlineRevision(node)]);
  }
  form.reset();
  fields.host.value = original.host;
  fields.ip.value = scope === 'replace' ? '' : original.ip || '';
  fields.operation.value = scope === 'replace' ? 'replace' : 'address';
  fields.operation.closest('label').hidden = Boolean(scope);
  fields.host.readOnly = scope === 'ip';
  fields.ip.readOnly = scope === 'domain' && Boolean(original.ip);
  $('#node-ip-needed').hidden = scope !== 'domain' || Boolean(original.ip);
  const hint = $('#node-address-hint');
  nodeError(dialog);
  function forgetCode() {
    clearTimeout(timer);
    code = '';
    copyCode.hidden = true;
    result.textContent = '';
  }
  function sameHostWarning() {
    const operation = change?.action || fields.operation.value;
    const host = change?.host || fields.host.value.trim();
    hint.dataset.i18n = operation === 'replace' ? 'nodeNewVpsHint' :
      scope === 'ip' ? 'nodeIpHint' : scope === 'domain' ? 'nodeDomainEditHint' : 'nodeAddressHint';
    hint.textContent = t(hint.dataset.i18n);
    $('#node-install-title').textContent = t(pending ? 'nodeContinue' : operation === 'replace' ? 'nodeReplace' :
      scope === 'ip' ? 'nodeEditIp' : scope === 'domain' ? 'nodeEditDomain' : 'nodeAddress');
    $('#node-same-host').hidden = pending || operation !== 'replace' ||
      host.toLowerCase().replace(/\.$/,'') !== original.host.toLowerCase();
  }
  fields.host.oninput = fields.operation.onchange = sameHostWarning;
  function paint(node) {
    const currentTarget = reviewTarget(node);
    if (currentTarget !== reviewKey) {
      reviewVersion++;
      if (waiting) nodeError(dialog,t('node_setup_stale'));
      waiting = null;
    }
    reviewKey = currentTarget;
    $('#node-install-host').textContent = nodeTitle(node) + ':' + node.port;
    const dual = Boolean(replacementRevision(change));
    const offline = !dual && !pending && Boolean(offlineRevision(node));
    sameHostWarning();
    if (offline) {
      $('#node-same-host').hidden = true;
      if (action !== 'apply_offline') nodeError(dialog);
    }
    const c = change;
    const editing = !pending && !c;
    const finished = pending && !c && node.status !== 'pending';
    const installer = pending || c?.action === 'replace';
    const addDomain = c?.action === 'address' && c.host !== original.host;
    const expired = c?.status === 'expired';
    if (expired || finished || c?.status !== 'waiting') forgetCode();
    const ipOnly = c?.action === 'address' && !addDomain && c.ip !== original.ip;
    const reissue = c?.action === 'replace' && (expired || (c.status === 'waiting' && !code));
    renew.hidden = pending || !(ipOnly || reissue);
    renew.textContent = t(ipOnly ? 'nodeReplace' : 'nodeRenew');
    renew.classList.toggle('primary', reissue);
    renew.classList.toggle('ghost', !reissue);
    $('#node-install-target').hidden = fields.ip.disabled = fields.host.disabled = fields.operation.disabled = !editing;
    const starting = installer && c?.status === 'syncing';
    const needsCert = finished && node.status === 'certificate' || c?.status === 'certificate';
    $('#node-install-guide').hidden = editing || (finished && !needsCert) || (expired && renew.hidden) || starting;
    $('#node-install-help').textContent = dual ? t(waiting ? 'nodeSafeWaiting' : 'nodeSwitchGuide') :
      offline ? t('nodeOfflineHelp') :
      reissue ? t(expired ? 'nodeReplaceExpired' : 'nodeCodeLost') :
      addDomain ? t('nodeDomainHint') : needsCert ? t('nodeTlsHelp') :
      ipOnly && c.status !== 'ready' ? t('nodeSameVpsPending') :
      c?.action === 'replace' && code ? t('nodeReplacementGuide') :
      installer && (!c || c.status === 'waiting')
        ? fill('nodeGuide',{port:original.port}) + ' ' + t('nodeTlsHelp')
        : t('nodeAwaitApply');
    if (c) {
      status.textContent = [c.host, c.ip, starting ? t('nodeSetupRunning') : nodeStatusText(c.status), t('nodeDeadline') + ' ' + dateText(c.expires_at,{dateStyle:'short',timeStyle:'short'})].filter(Boolean).join(' · ');
    } else {
      status.textContent = finished ? nodeDisplayStatus(node) : pending ? t('nodeResume') : '';
    }
    status.hidden = !status.textContent;
    action = finished ? '' : pending ? 'install' : offline ? 'apply_offline' : c ? 'apply' : fields.operation.value;
    submit.hidden = Boolean(waiting) || finished || starting || (c && !pending && c.status !== 'ready') || Boolean(code);
    submit.textContent = t(dual ? 'nodeSafe' : offline ? 'nodeSwitchNow' : pending ? (c ? 'nodeRenew' : 'nodeStart') : c ? 'nodeVerify' : 'nodePrepare');
    immediate.hidden = !dual;
    immediate.parentElement.classList.toggle('node-switch-actions',dual);
    cancel.hidden = !c;
    copyCode.hidden = !code;
    command = retryCommand = '';
    if (addDomain && /^[A-Za-z0-9.-]+$/.test(c.host) && /^[a-f0-9]{24}$/.test(c.id)) {
      command = `sudo any-node add-domain '${c.host}' --change-id '${c.id}'`;
    }
    else if (installer && !finished && !reissue && (!c || c.status === 'waiting') && /^\d+\.\d+\.\d+$/.test(shownVersion) &&
        location.protocol === 'https:' && /^[a-z0-9.:[\]-]+$/i.test(location.host)) {
      command = installerCommand(`--node '${location.origin}'`);
      if (c?.action === 'replace' && code) {
        retryCommand = `sudo /usr/local/sbin/any-node enroll '${location.origin}' && sudo /usr/local/sbin/any-node sync`;
      }
    }
    retryGuide.hidden = !retryCommand;
    if (retryGuide.hidden) retryGuide.open = false;
    copyCommand.dataset.i18n = retryCommand ? 'nodeCopyInstaller' : 'nodeCopyCommand';
    copyCommand.textContent = t(copyCommand.dataset.i18n);
    copyCommand.hidden = !command;
  }
  renderNodeSetup = fresh => {
    if (!dialog.open || dialog.classList.contains('is-closing') || dialog.hasAttribute('data-busy')) return;
    const node = registeredNode(original.id);
    if (!node || (change?.id !== node.change?.id && !(pending && node.status !== 'pending' && !node.change))) {
      forgetCode();
      action = '';
      waiting = null;
      reviewVersion++;
      immediate.hidden = submit.hidden = cancel.hidden = $('#node-install-guide').hidden = true;
      return nodeError(dialog,t('node_setup_stale'));
    }
    change = node.change;
    paint(node);
    // Only a new node read may complete safe mode. A language change or cached
    // repaint cannot authorize a switch, and closing this dialog abandons it.
    if (waiting && fresh && nodesVisible()) {
      if (change.sessions_in_use === true) waiting.sawBusy = true;
      if (change.sessions_in_use === false) void send('apply',waiting);
    }
  };
  const copy = async (value, label, title) => {
    if (!value) return;
    try { await copyText(value); result.textContent = t(label); }
    catch { await askAction({title,message:t('clipboardUnavailable'),confirmLabel:'done',copy:value}); }
  };
  copyCommand.onclick = () => copy(command,'tunnelInstallerCopied',copyCommand.dataset.i18n);
  copyCode.onclick = () => copy(code,'nodeCopied','nodeCopyCode');
  copyRetry.onclick = () => copy(retryCommand,'tunnelInstallerCopied','nodeCopyRetry');
  function waitForIdle(sawBusy) {
    waiting = {version:reviewVersion,sawBusy};
    nodeError(dialog);
    paint(registeredNode(original.id));
  }
  async function send(operation, resume = null) {
    if (!operation || !dialog.open || dialog.classList.contains('is-closing') ||
        dialog.hasAttribute('data-busy') || $('#action-dialog').open) return;
    const current = change?.id;
    const force = operation === 'apply_immediate';
    const offline = operation === 'apply_offline';
    const applying = force || offline || operation === 'apply';
    const renewing = operation === 'renew_replace';
    const revision = change?.offline_revision, version = reviewVersion;
    const proof = replacementRevision(change);
    const dual = proof && (force || operation === 'apply');
    const reviewed = () => dialog.open && !dialog.classList.contains('is-closing') && version === reviewVersion &&
      reviewTarget(registeredNode(original.id)) === reviewKey;
    if (force && !proof) return;
    if (resume) {
      if (!dual || operation !== 'apply' || resume !== waiting || resume.version !== version ||
          change.sessions_in_use !== false || !reviewed()) return;
      waiting = null;
    } else if (applying || renewing || operation === 'cancel' || (operation === 'install' && change && change.status !== 'expired')) {
      // Starting another action abandons safe mode, even if its prompt is dismissed.
      if (waiting) {
        waiting = null;
        if (!reviewed()) return nodeError(dialog,t('node_setup_stale'));
        paint(registeredNode(original.id));
      }
      const title = operation === 'cancel' ? 'nodeDiscard' : applying ? 'nodeVerify' : 'nodeRenew';
      const discard = change.action === 'replace' ? 'nodeCancelVps' : 'nodeDiscardHint';
      const hint = applying ? 'nodeVerifyConsent' : operation === 'cancel' ? discard : 'nodeReplaceCode';
      const source = registeredNode(original.id);
      if (dual && !reviewed()) return nodeError(dialog,t('node_setup_stale'));
      const prompt = dual ? {
        title:force ? 'nodeImmediate' : 'nodeSafe', approveLabel:force ? 'nodeImmediateConfirm' : 'nodeSafe', danger:force,
        message:nodeTitle(source) + ':' + source.port + (source.ip ? ' · ' + source.ip : '') +
          '\n→ ' + change.host + ':' + source.port + ' · ' + change.ip + '\n\n' +
          t(force ? 'nodeImmediateConsent' : 'nodeSafeConsent')
      } : renewing ? {
        title:change.action === 'address' ? 'nodeReplace' : 'nodeRenew', approveLabel:'nodeRenew',
        message:change.host + ' · ' + change.ip + '\n\n' + t(change.action === 'address' ? 'nodeToVpsConsent' : 'nodeReplaceCode')
      } : offline ? {
        title:'nodeSwitchNow', approveLabel:'nodeOfflineConfirm', danger:true,
        message:change.host + ' · ' + change.ip + '\n\n' + t('nodeOfflineConsent')
      } : {title,message:t(hint),danger:operation === 'cancel'};
      if (!await askAction(prompt) || !dialog.open || dialog.classList.contains('is-closing')) return;
      // A poll can replace the target or report that the old server has come back
      // while the administrator reads the confirmation. Never reuse that approval.
      if (applying && (version !== reviewVersion || (!force && operation !== action) ||
          ((dual || offline) && !reviewed()))) {
        return nodeError(dialog,t(offline ? 'node_offline_changed' : 'node_setup_stale'));
      }
      if (change?.id !== current || ((renewing || operation === 'cancel') && version !== reviewVersion)) {
        return nodeError(dialog,t('node_setup_stale'));
      }
      if (dual && !force && change.sessions_in_use !== false) return waitForIdle(true);
    }
    nodeDialogLock(dialog,true);
    if (force) {
      submit.classList.remove('is-loading');
      setBusy(immediate,true);
    }
    try {
      const details = dual ? {change_id:current,replacement_revision:proof,...(force ? {confirm_disconnect:true} : {})} :
        offline ? {change_id:current,offline_revision:revision} :
        ['apply','cancel','renew_replace'].includes(operation) ? {change_id:current} :
        operation === 'install' ? {} : {host:fields.host.value.trim(),ip:fields.ip.value.trim(),
          node_revision:original.node_revision,...(scope && scope !== 'replace' ? {scope} : {})};
      const response = await api(nodeRequestPath(original.id,'setup'),'POST',{action:operation,...details});
      if (response.applied || response.cancelled) {
        await closeModal(dialog);
        toast(t('done'));
      } else {
        forgetCode();
        change = response.change;
        code = response.code || '';
        if (code) timer = setTimeout(() => {
          forgetCode();
          if (change) change = {...change,status:'expired'};
          paint({...original, change});
        }, Math.min(900000, Math.max(0,change.expires_at * 1000 - Date.now() - serverOffset*1000)));
        paint({...original, change});
      }
      await reloadAfterNodeWrite();
    } catch (error) {
      if (offline && error.code === 'node_offline_changed') {
        action = '';
        submit.hidden = true;
      }
      const blocked = applying && change?.action === 'replace' && error.code === 'node_in_use';
      // A new connection can win the race with a safe apply. After a rejection,
      // do not keep posting on successive idle reports with no intervening usage.
      if (dual && !force && blocked && reviewed() && (!resume || resume.sawBusy)) return waitForIdle(false);
      if (resume && reviewed()) paint(registeredNode(original.id));
      nodeError(dialog,blocked ? t(dual ? 'nodeSafeBlocked' : 'nodeSwitchBlocked') : error.message);
    } finally {
      nodeDialogLock(dialog,false);
      if (force) setBusy(immediate,false);
    }
  }
  form.onsubmit = event => {
    event.preventDefault();
    if (!submit.hidden) void send((change || pending) ? action : fields.operation.value);
  };
  cancel.onclick = () => send('cancel');
  immediate.onclick = () => { if (!immediate.hidden) void send('apply_immediate'); };
  renew.onclick = () => { if (!renew.hidden) void send('renew_replace'); };
  dialog.addEventListener('close', () => {
    forgetCode();
    retryGuide.open = false;
    waiting = null;
    immediate.onclick = renew.onclick = copyRetry.onclick = null;
    fields.host.oninput = fields.operation.onchange = null;
    copyCommand.onclick = copyCode.onclick = form.onsubmit = cancel.onclick = renderNodeSetup = null;
    form.reset();
  },{once:true});
  paint(original);
  dialog.showModal();
}

// Apply exactly the selection and fingerprint returned by the preview.
// Polls may refresh cards behind the dialog, never the reviewed snapshot.
async function openNodeAccess({id, username, start, accountId} = {}) {
  const dialog = $('#node-access'), form = dialog.querySelector('form');
  if (dialog.open) return;
  const expected = username && (accountId ?? cachedState?.users?.find(user => user.username === username)?.favorite_id);
  const mode = $('#node-mode'), select = $('#node-select'), search = $('#node-search');
  const list = $('#node-members'), targets = $('#node-access-targets'), destination = $('#node-destination');
  const editor = $('#node-access-edit'), review = $('#node-review');
  const submit = $('#node-submit');
  const title = $('#node-access-name');
  const selected = new Set(username ? [username] : []);
  let view, matches = [], memberRequest, stale = false;
  nodeError(dialog);
  form.reset();
  editor.hidden = submit.hidden = true;
  title.textContent = t('loading');
  dialog.showModal();
  const controller = new AbortController();
  const {signal} = controller;
  dialog.addEventListener('close', () => {
    controller.abort();
    form.onsubmit = mode.onchange = search.oninput = select.onclick = $('#node-clear').onclick = null;
    list.replaceChildren();
    $('#node-changes').replaceChildren();
  },{once:true});
  try {
    view = await api('/api/nodes/access', 'GET', undefined, {signal});
    if (signal.aborted) return;
    if (!view.revision || !Array.isArray(view.customers) || !Array.isArray(view.nodes)) throw new Error(t('node_invalid'));
  } catch (error) {
    if (!signal.aborted) { title.textContent = ''; nodeError(dialog,error.message); }
    return;
  }
  let byId = new Map(view.nodes.map(n => [n.id,n]));
  let source = byId.get(id);
  const individual = username && view.customers.find(u => u.username === username);
  if ((id && !source) || (username && (!validPin(expected) || individual?.favorite_id !== expected))) {
    title.textContent = '';
    return nodeError(dialog,t('node_changed'));
  }
  const describe = ids => ids.map(key => byId.has(key) ? nodeTitle(byId.get(key)) : key).join(', ');
  const permissions = u => u.node_all ? t('nodeAll') : u.general ? t('tunnelReleased') :
    describe(u.nodes || []) || t('nodeNoGrant');
  const summary = u => [permissions(u), u.tunnel_all ? t('accessAll') :
    (u.tunnels || []).join(' · ')].filter(Boolean).join(' · ');
  const privateLabel = source?.private ? 'nodeShared' : 'nodePrivate';
  const privateHint = source?.private ? 'nodeConfirmShare' : 'nodeConfirmPrivate';
  const mayChoose = action => action === 'selected';
  // Hide the main server only in the individual picker. The impact
  // preview and bulk controls still need the complete server map.
  const selectableNodes = individual ? view.nodes.filter(node => node.id !== 'local') : view.nodes;
  function selectedTargets() {
    const checked = checkedGates(targets);
    if (!individual || !checked.length) return checked;
    // 'selected' replaces all explicit grants. Retain the main server only
    // when it was already granted, without moving it ahead of remote nodes.
    const previous = individual.nodes || [];
    const localIndex = previous.indexOf('local');
    const next = previous.filter(key => checked.includes(key));
    const retained = next.length;
    next.push(...checked.filter(key => !previous.includes(key)));
    if (localIndex !== -1) {
      // Do not move a surviving remote node ahead of a previously earlier local grant.
      const afterLocal = previous.slice(localIndex + 1).find(key => checked.includes(key));
      next.splice(afterLocal ? next.indexOf(afterLocal) : Math.max(retained, localIndex), 0, 'local');
    }
    return next;
  }
  const readOnly = () => ['assigned','online'].includes(mode.value);
  const choices = source ?
    {assigned:'nodeAssigned',online:'onlineNow',add:'nodeAddMember',transfer:'nodeMoveMember',remove:'nodeRemoveMember',private:privateLabel} :
    {selected:'nodeReplaceSelection',all:'nodeAll',general:'nodeReset'};
  title.textContent = source ? nodeTitle(source) : username ? username + ' · ' + summary(individual) : t('nodeKeepTunnel');
  mode.replaceChildren(...Object.entries(choices).map(([value,label]) => new Option(t(label),value)));
  mode.value = start || (individual?.node_all ? 'all' : 'selected');
  function countSelected() {
    $('#node-member-count').textContent = readOnly() ? t(choices[mode.value]) + ' · ' + (mode.value === 'online' && source.online == null ? '—' : matches.length) :
      fill('accessSelected',{count:selected.size});
    if (stale && readOnly()) $('#node-member-count').textContent += ' · ' + t('nodeListStale');
  }
  function displayCustomers() {
    const query = search.value.trim().toLowerCase();
    const available = mode.value !== 'online' || source.online != null;
    matches = view.customers.filter(user => {
      if (!user.username.toLowerCase().includes(query)) return false;
      if (!source) return true;
      if (mode.value === 'online') return available && user.online.includes(id);
      const assigned = user.nodes.includes(id);
      return mode.value === 'add' ? !assigned : assigned;
    });
    const read = readOnly();
    select.textContent = t(query ? 'tunnelSelectShown' : 'nodeSelectAll');
    select.disabled = !matches.length;
    list.replaceChildren(...matches.map(user => {
      const row = document.createElement(read ? 'div' : 'label');
      row.className = 'access-check';
      if (!read) {
        const input = document.createElement('input');
        input.type = 'checkbox';
        input.checked = selected.has(user.username);
        input.value = user.username;
        row.append(input);
      }
      const label = document.createElement('span');
      label.textContent = user.username;
      const includeStatus = ['expired','disabled'].includes(user.status);
      const online = source ? user.online.includes(id) : user.online.length > 0;
      if (includeStatus || online || (read && source)) {
        const mark = document.createElement('b');
        mark.className = includeStatus || source?.online === null ? 'node-muted' : online ? 'node-online' : 'muted';
        mark.textContent = ' · ' + t(includeStatus ? user.status : online ? 'online' :
          source.online == null ? 'moveUnavailable86' : 'nodeNoSessionsHere');
        label.append(mark);
      }
      const detail = document.createElement('small');
      detail.textContent = summary(user);
      label.append(detail);
      if (user.pending_move) {
        const queue = document.createElement('small');
        queue.className = 'move-flag';
        queue.textContent = pendingMoveLabel(user.pending_move) + ' · ' + pendingMoveReason(user.pending_move, true);
        label.append(queue);
      }
      row.append(label);
      return row;
    }));
    if (!matches.length) list.textContent = t(available ? 'noMatchingCustomers' : 'unavailable');
    countSelected();
  }
  // Read membership, presence and pending status from the same snapshot. A
  // response from a previous mode must never change an edit or its revision.
  async function refreshMembers() {
    if (memberRequest || !dialog.open || editor.hidden || document.hidden || !readOnly()) return;
    const request = memberRequest = new AbortController();
    try {
      const next = await api('/api/nodes/access', 'GET', undefined, {signal:request.signal});
      if (request.signal.aborted || !dialog.open || !readOnly()) return;
      if (!next.revision || !Array.isArray(next.customers) || !Array.isArray(next.nodes)) throw new Error();
      const nodes = new Map(next.nodes.map(n => [n.id,n]));
      const current = nodes.get(id);
      if (!current || current.host !== source.host || current.private !== source.private) {
        editor.hidden = true;
        nodeError(dialog,t('node_changed'));
        return;
      }
      const top = list.scrollTop;
      view = next;
      byId = nodes;
      source = current;
      title.textContent = nodeTitle(source);
      stale = false;
      displayCustomers();
      list.scrollTop = top;
    } catch {
      if (!request.signal.aborted && dialog.open && readOnly()) {
        stale = true;
        countSelected();
      }
    } finally {
      if (memberRequest === request) memberRequest = null;
    }
  }
  function setMode() {
    memberRequest?.abort();
    memberRequest = null;
    const operation = mode.value;
    nodeError(dialog);
    editor.hidden = false;
    submit.hidden = readOnly();
    if (!username) selected.clear();
    search.value = destination.value = '';
    $('#node-destination-field').hidden = destination.disabled = operation !== 'transfer';
    destination.required = !destination.disabled;
    if (operation === 'transfer') destination.replaceChildren(new Option(t('nodeChoose'),''),
      ...view.nodes.filter(n => n.id !== id && n.ready).map(n => new Option(nodeTitle(n),n.id)));
    targets.hidden = !mayChoose(operation);
    if (targets.hidden) targets.replaceChildren();
    else if (!selectableNodes.length) {
      targets.textContent = t('nodeEmpty');
      submit.hidden = true;
    } else nodeChecks(targets,selectableNodes,individual?.nodes || []);
    $('#node-customers').hidden = Boolean(username || operation === 'private');
    $('#node-selectors').hidden = readOnly();
    const hint = {private:privateHint,all:'nodeAllHint',selected:'nodeSelectHint',general:'nodeResetHint',
      transfer:'moveQueue87',remove:'nodeRemoveHint',add:'nodeSelectHint',assigned:source?.private ? 'nodePrivate' : 'nodeShared'};
    $('#node-access-hint').textContent = [
      hint[operation] ? t(hint[operation]) : '',
      ['selected','general','all'].includes(operation) ? t('moveQueue87') : ''
    ].filter(Boolean).join(' ');
    if (!$('#node-customers').hidden) displayCustomers();
  }
  function showPreview(payload,result) {
    if (!result.preview_token || !result.changes?.length && !result.pending?.length && payload.mode !== 'private') throw new Error(t('accessNoChanges'));
    if (!/^[0-9a-f]{72}$/.test(result.preview_token)) throw new Error(t('node_changed'));
    const pending = result.pending || [];
    const changes = pending.concat(result.changes || []);
    const detail = (row,step) => {
      const ids = row[step] || [];
      if (row[step+'_all']) return t('nodeAll');
      if (row[step+'_general']) return t('tunnelReleased') + (ids.length ? ' · ' + describe(ids) : '');
      return describe(ids) || t('nodeNoGrant');
    };
    $('#node-impact').textContent = permissionImpact(result) +
      (result.expires_at ? ' · ' + t('nodeDeadline') + ' ' + dateText(result.expires_at,{timeStyle:'medium'}) : '');
    const items = $('#node-changes');
    items.hidden = changes.length === 0;
    items.replaceChildren(...changes.map((row,index) => {
      const item = document.createElement('li');
      const path = document.createElement('small');
      item.textContent = row.username;
      path.textContent = detail(row,'before') + ' → ' + detail(row,'after');
      item.append(path);
      moveBadge(item, row, index < pending.length);
      return item;
    }));
    const warnings = [];
    if (payload.mode === 'private') warnings.push(t(privateHint));
    if (changes.some(c => c.before_general && !c.after_general)) warnings.push(t('nodeGeneralEnds'));
    if (changes.some(c => c.before_all && !c.after_all)) warnings.push(t('nodeAllEnds'));
    if (result.unconfirmed?.length) warnings.push(t('nodeUnconfirmed') + ' · ' + describe(result.unconfirmed));
    if (result.remote_pending) warnings.push(t('nodeRemotePending'));
    if (result.disconnect_count) warnings.push(t('nodeTransferHint'));
    const alert = $('#node-private-impact');
    alert.hidden = !warnings.length;
    alert.textContent = warnings.join(' ');
    return askAction({title:'confirmAction', review,
      message:[source ? nodeTitle(source) : username, t(choices[payload.mode])].filter(Boolean).join(' · ')});
  }
  list.addEventListener('change', event => {
    const input = event.target;
    if (input.checked) selected.add(input.value);
    else selected.delete(input.value);
    countSelected();
  }, {signal});
  search.oninput = displayCustomers;
  select.onclick = () => { matches.forEach(user => selected.add(user.username)); displayCustomers(); };
  $('#node-clear').onclick = () => { selected.clear(); displayCustomers(); };
  mode.onchange = setMode;
  form.onsubmit = async event => {
    event.preventDefault();
    if (dialog.hasAttribute('data-busy') || readOnly()) return;
    const operation = mode.value;
    const payload = {revision:view.revision,mode:operation,members:[...selected],preview:true,
      nodes:operation === 'transfer' ? [id,destination.value] : mayChoose(operation) ? selectedTargets() : source ? [id] : [],
      ...(operation === 'private' ? {private:!source.private} : {})};
    if (operation !== 'private' && !payload.members.length) return nodeError(dialog,t('accessPickMember'));
    if (mayChoose(operation) && !payload.nodes.length) return nodeError(dialog,t('nodeChoose'));
    nodeDialogLock(dialog,true);
    editor.inert = true;
    try {
      const preview = await api('/api/nodes/access','POST',payload);
      if (!dialog.open || !await showPreview(payload,preview) || !dialog.open) return;
      const response = await api('/api/nodes/access','POST',
        {...payload, preview:false, preview_token:preview.preview_token});
      await closeModal(dialog);
      if (response.queued) toast(fill('moveQueued87',{count:response.queued}));
      else toast(t(response.sessions_pending ? 'tunnelSessionsPending' : response.remote_pending ? 'nodeRemotePending' : 'nodeAccessSaved'),
        Boolean(response.sessions_pending));
      if (nodesVisible()) await reloadAfterNodeWrite();
      else await syncCustomers({force:true});
    } catch (error) {
      nodeError(dialog,error.message);
    } finally {
      editor.inert = false;
      nodeDialogLock(dialog,false);
    }
  };
  setMode();
  if (source) {
    const timer = setInterval(refreshMembers, 15000);
    document.addEventListener('visibilitychange', refreshMembers, {signal});
    signal.addEventListener('abort', () => {
      clearInterval(timer);
      memberRequest?.abort();
    }, {once:true});
  }
}
$('#node-access-bulk').onclick = () => openNodeAccess();

function engineLabel(engine, local = false) {
  if (typeof engine?.version !== 'string' || !/^\d{1,5}\.\d{1,5}\.\d{1,5}$/.test(engine.version)) return null;
  const build = engine.build;
  if (local && build === 'mobile-relay' && engine.version === '1.6.1') return '1.6.1 · mobile-relay';
  if (!['system','stock','oneconnect','sleep','mobile','mobile-recovery','mobile-adaptive'].includes(build)) return null;
  return engine.version + ' · ' + (build === 'system' ? t('engineSystem') : build === 'stock' ? t('engineStock') : build);
}

function engineDetails(engine, localEngine, comparison) {
  const running = engineLabel(engine), main = engineLabel(localEngine, true);
  // Only the server can compare the daemon and worker files. Equal version
  // numbers alone cannot distinguish patched builds or incomplete reports.
  let state = 'engineUnknown';
  if (running && main) {
    if (comparison === 'different') state = 'engineDifferent';
    if (comparison === 'same' && running === main) state = 'engineSame';
  }
  return {running:running || t('unknown'), main:main || t('unknown'), state};
}

const enginePhases = {
  queued:'engineQueued', waiting:'engineWaiting', running:'engineRunning', installed:'engineInstalled', busy:'engineBusy',
  platform:'enginePlatformError', release:'engineReleaseError', download:'engineDownloadError',
  stage:'engineStageError', verify:'engineVerifyError', launch:'engineLaunchError',
  unchanged:'engineUnchanged', failed:'engineFailed', rolled_back:'engineRollback', expired:'engineExpired'
};

const ubuntuReleases = {ubuntu22:'22.04', ubuntu24:'24.04', ubuntu26:'26.04'};

function hostLabel(host) {
  if (!host) return '';
  const arch = ['amd64','arm64'].includes(host.arch) ? host.arch : '';
  const ubuntu = host.os === 'ubuntu' && /^[0-9]{2}\.[0-9]{2}$/.test(host.release);
  const name = [ubuntu ? `Ubuntu ${host.release}` : '', arch].filter(Boolean).join(' ');
  if (ubuntu && arch === 'amd64' && Object.values(ubuntuReleases).includes(host.release)) return name;
  return [name, t('engineUnsupported')].filter(Boolean).join(' · ');
}

function renderSystemCompatibility(view) {
  const box = $('#host-compatibility');
  box.hidden = !Object.hasOwn(view, 'local_platform');
  if (box.hidden) return;
  $('#panel-platform').textContent = t('platformPanel') + ' · ' + (hostLabel(view.local_platform) || t('unknown'));
  const roles = ['platformPanel','platformNode','platformTunnel','platformEngine'];
  $('#platform-targets').innerHTML = Object.entries(ubuntuReleases).map(([code,release]) => {
    const rows = roles.map(role => {
      const state = code === 'ubuntu26' && role === 'platformEngine' ? 'platformLabOnly' :
        role === 'platformPanel' || code === 'ubuntu26' ? 'platformTrial' : 'platformTarget';
      return `<div><dt>${escapeHtml(t(role))}</dt><dd data-status="${state}">${escapeHtml(t(state))}</dd></div>`;
    });
    return `<section><h4>Ubuntu ${release} amd64</h4><dl>${rows.join('')}</dl></section>`;
  }).join('');
}

function enginePlatform(value, host) {
  const label = hostLabel(host) || (Object.hasOwn(ubuntuReleases, value) ? `Ubuntu ${ubuntuReleases[value]} amd64` : '');
  if (value === 'ubuntu26') return label + ' · ' + t('platformEngine') + ' · ' + t('platformLabOnly');
  if (value === 'unsupported' && !label) return t('engineUnsupported');
  return label;
}

function engineWaitTicket(node) {
  const sync = node?.engine_sync;
  return sync?.phase === 'waiting' && typeof sync.ticket === 'string' && /^[a-f0-9]{24}$/.test(sync.ticket)
    ? sync.ticket : null;
}

function nodeEngineProfile(node) {
  const profile = node?.engine_sync?.profile;
  if (profile === 'login' && node.legacy_prompt === true && node.engine?.build === 'system' &&
      !node.maintenance && ['ubuntu22','ubuntu24'].includes(node.engine_platform) &&
      nodeRouting?.local_engine?.build === 'mobile-relay' && nodeRouting.local_engine.version === '1.6.1') return profile;
  if (!['ubuntu22','ubuntu24'].includes(node?.engine_platform) || node?.engine?.version !== '1.6.1' ||
      nodeRouting?.local_engine?.build !== 'mobile-recovery' || nodeRouting.local_engine.version !== '1.6.1') return null;
  if (node.engine.build === 'mobile-recovery' && profile === 'video') return profile;
  if (node.engine.build === 'mobile-adaptive' && profile === 'restore') return profile;
  return null;
}

function engineAction(profile) {
  if (profile === 'login') return 'engineLogin';
  return profile === 'video' ? 'engineVideo' : profile === 'restore' ? 'engineVideoRestore' : 'engineAlign';
}

function engineTarget(node) {
  if (!node || (node.engine_platform != null && !['ubuntu22','ubuntu24'].includes(node.engine_platform)) ||
      (node.host_platform && (node.host_platform.os !== 'ubuntu' || node.host_platform.arch !== 'amd64' ||
        node.host_platform.release !== ubuntuReleases[node.engine_platform])) ||
      node.status !== 'ready' || activeNodeChange(node) ||
      aligningEngine(node) || ['queued','running','verifying'].includes(node.update?.phase)) return null;
  const profile = nodeEngineProfile(node);
  if (profile === 'login') return engineLabel({version:'1.6.1',build:'mobile-recovery'});
  if (profile === 'video') return engineLabel({version:'1.6.1',build:'mobile-adaptive'});
  return profile === 'restore' || node.engine_sync?.available === true ? engineLabel(nodeRouting.local_engine) : null;
}

function nodeEngineCard(node, connected) {
  const info = engineDetails(connected ? node.engine : null, nodeRouting.local_engine, node.engine_comparison);
  const platform = connected && enginePlatform(node.engine_platform, node.host_platform);
  const phase = node.engine_sync?.phase;
  // The pending request belongs to the panel and can still be cancelled offline.
  const ticket = engineWaitTicket(node);
  const historical = phase === 'expired' && node.status === 'ready';
  const progress = historical ? 'nodePastSync' : phase && ((connected || ticket) && Object.hasOwn(enginePhases,phase) ? enginePhases[phase] : 'engineUnconfirmed');
  const target = connected && engineTarget(node);
  const profile = nodeEngineProfile(node);
  const action = engineAction(profile);
  const loginHint = target && node.legacy_prompt === true && node.engine?.build === 'system' &&
    (profile === 'login' || ['oneconnect','sleep','mobile','mobile-recovery','mobile-adaptive'].includes(nodeRouting.local_engine?.build));
  return `<dl class="node-engines">
    <div><dt>${escapeHtml(t('vpnEngine'))}</dt><dd>${escapeHtml(info.running)}${platform ? `<br><small class="node-engine-platform muted">${escapeHtml(platform)}</small>` : ''}</dd></div>
    <div><dt>${escapeHtml(t('mainEngine'))}</dt><dd>${escapeHtml(info.main)}</dd></div>
    <div class="node-compare" data-comparison="${info.state}">
      <dt>${escapeHtml(t('engineFiles'))}</dt><dd>${escapeHtml(t(info.state))}</dd>
    </div>
  </dl>
  ${progress || target ? `<div class="node-engine-action">
    ${loginHint ? `<small class="node-login-hint muted">${escapeHtml(t('engineLoginHint'))}</small>` : ''}
    ${progress ? `<span role="status" class="node-update-status" ${historical ? "data-historical " : ""}data-phase="${progress === 'engineUnconfirmed' ? 'unknown' : escapeHtml(phase)}">${escapeHtml(t(progress))}</span>` : ''}
    ${target ? `<button class="button ghost" type="button" data-node-align="${escapeHtml(node.id)}">${escapeHtml(t(action))}</button>` : ''}
    ${target && phase === 'busy' ? `<button class="button ghost" type="button" data-node-align-wait="${escapeHtml(node.id)}">${escapeHtml(t('engineWait'))}</button>` : ''}
    ${ticket ? `<button class="button ghost" type="button" data-node-align-cancel="${escapeHtml(node.id)}">${escapeHtml(t('engineCancelWait'))}</button>` : ''}
  </div>` : ''}`;
}

const updatePhases81 = { queued:'nodeUpdateQueued', running:'nodeUpdateRunning', verifying:'nodeUpdateVerifying',
  installed:'nodeUpdateInstalled', failed:'nodeUpdateFailed', expired:'nodeUpdateExpired' };
function nodeUpdateReport(node) {
  const {phase, version} = node.update || {};
  if (!Object.hasOwn(updatePhases81, phase)) return {};
  const historical = version && node.version && (phase === 'installed' && version !== node.version ||
    (['expired','failed'].includes(phase) && isNodeUpdateAvailable(version, node.version)));
  const text = [historical && t('nodePreviousUpdate'), t(updatePhases81[phase]), version && 'v'+version].filter(Boolean).join(' · ');
  return {phase:historical ? 'historical' : phase, text};
}
let fleetReadAt = 0;
function nodeSampleFresh(at, ttl = 65) {
  const measured = nodeRouting.measured_at;
  const now = Number.isFinite(measured) ? measured + Math.max(0,performance.now()-fleetReadAt)/1000 : Date.now()/1000 + serverOffset;
  return Number.isSafeInteger(at) && at <= now && now-at <= ttl;
}
function nodeCapacityCurrent90(sample, ttl) {
  return sample && nodeSampleFresh(sample.at, ttl)
    && Number.isSafeInteger(sample.used) && sample.used >= 0 && Number.isSafeInteger(sample.limit) && sample.limit > 0;
}
function nodeReportKey(node) {
  if (!['ready','vpn'].includes(node.status)) return Object.hasOwn(nodeLabels,node.status) ? nodeLabels[node.status] : 'unknown';
  if (!nodeSampleFresh(node.last_seen)) return 'nodeUnknownPorts';
  const {tcp, udp} = node.listeners || {};
  if (tcp === true && udp === false) return 'nodeOnlyTcp';
  if (node.status === 'vpn' || tcp === false || udp === false) return 'nodeVpn';
  // Older agents can report a healthy VPN without probing both listeners or the address pool.
  const unconfirmed = tcp !== true || udp !== true;
  if (isNodeUpdateAvailable(node.version, '1.8.96') &&
      (unconfirmed || ['unknown','configured'].includes(node.capacity_basis))) return 'nodeLimitedReport';
  return unconfirmed ? 'nodeUnknownPorts' : 'nodeReady';
}
function nodeDisplayStatus(node) {
  return t(nodeReportKey(node));
}
function nodeFormText(node) {
  if (node.login_form === 'split') return t('nodeSplitForm');
  if (node.login_form === 'single') return t('nodeSingleForm');
  if (node.login_form === 'single_oneconnect_split') return t('nodeSingleForm') + ' · ' + t('nodeOneSplit');
  return t('unknown');
}
function legacyNodeCapacity(node) {
  return node.capacity_basis === undefined && node.status === 'ready' &&
    !node.maintenance && !node.usage_pending && !activeNodeChange(node) &&
    node.listeners?.tcp !== false && node.listeners?.udp !== false &&
    (!Object.hasOwn(node,'last_seen') || nodeSampleFresh(node.last_seen));
}
function nodeFreeSlots(node) {
  const sample = node.capacity;
  return node.capacity_basis === 'pool' && node.listeners?.tcp === true && node.listeners?.udp === true &&
    node.status === 'ready' && !node.maintenance && !node.usage_pending &&
    !activeNodeChange(node) && nodeSampleFresh(node.last_seen) && nodeCapacityCurrent90(sample, 65) &&
    sample.at === node.last_seen && Number.isSafeInteger(node.client_limit) && Number.isSafeInteger(node.pool_slots) &&
    sample.limit === Math.min(node.client_limit, node.pool_slots) &&
    sample.free === Math.max(0, sample.limit - sample.used) ? sample.free : null;
}
function renderFleet81() {
  if (!nodeRouting) return;
  const box = $('#fleet81'), nodes = nodeRouting.nodes, latest = updateInfo?.latest;
  const ready = nodes.filter(n => nodeEligible(n,latest)).length;
  $('#fleet81-count').textContent = fill('fleetCount',{total:nodes.length, ready});
  if (!box.open) return;
  const query = $('#fleet81-find').value.trim().toLowerCase();
  const outdated = $('#fleet81-outdated').checked;
  const rows = [];
  const e = escapeHtml;
  function row(name, sub, version, status, phase, sample, ttl, node = null) {
    const free = node && nodeFreeSlots(node);
    const legacy = node && legacyNodeCapacity(node);
    const current = nodeCapacityCurrent90(sample, ttl) && (!node || legacy || free !== null);
    const configured = node && nodeSampleFresh(node.last_seen) && Number.isSafeInteger(node.client_limit);
    const noPool = node && nodeSampleFresh(node.last_seen) && !Number.isSafeInteger(node.pool_slots) &&
      (configured || node.capacity_basis === 'unknown');
    const reserve = current && Number.isSafeInteger(sample.spare) && sample.spare >= 0 && sample.spare <= sample.limit;
    const peak = current && fill('fleetAt',{count:sample.samples,peak:sample.peak});
    const stamp = current && dateText(sample.at,{dateStyle:'short',timeStyle:'medium'});
    const tone = ['failed','expired','warning'].includes(phase) ? 'warn' : phase === 'installed' ? 'ok' : '';
    rows.push(`<li class="fleet-row">
      <div><b>${e(name)}</b><small>${e(sub)}</small></div>
      <div><b>${e(version ? 'v'+version : t('fleetMissing'))}</b><small data-tone="${tone}">${e(status)}</small></div>
      <div><small>${e(t(current || !configured ? 'fleetSlots' : 'nodeConfigured'))}</small>
        <b>${current ? e(sample.used+' / '+sample.limit) : configured ? e(node.client_limit) : '—'}</b>
        ${current ? `<progress value="${Math.min(sample.used,sample.limit)}" max="${sample.limit}" aria-label="${e(t('fleetSlots'))}"></progress>` : ''}
        ${free !== null ? `<small>${e(t('nodeFreeNow'))}</small><b>${e(free)}</b>` : ''}</div>
      <div><small>${e(t(legacy ? 'nodeTheoretical' : node ? 'nodePeakFree' : 'fleetReserve'))}</small>
        <b>${reserve ? e(sample.spare) : '—'}</b>
        <small>${current ? e(peak) : e(t(noPool ? 'nodePoolUnknown' : 'fleetInput'))}</small>${current ? `<small>${e(stamp)}</small>` : ''}</div>
    </li>`);
  }
  if (!query && !outdated) row(t('fleetPanel'), t('panelVersion'), shownVersion, '', '', nodeRouting.local_capacity,180);
  for (const n of nodes) {
    if (query && ![n.name,n.host].some(x => x?.toLowerCase().includes(query))) continue;
    const behind = isNodeUpdateAvailable(n.version,latest);
    if (outdated && !behind) continue;
    const {phase, text} = nodeUpdateReport(n);
    const status = [];
    const state = nodeReportKey(n);
    if (state !== 'nodeReady') status.push(t(state));
    if (text) status.push(text);
    if (behind && !['queued','running','verifying'].includes(phase)) status.push(fill('nodeUpdateAvailable',{version:latest}));
    if (activeNodeChange(n) || aligningEngine(n)) status.push(t('fleetBusy'));
    if (n.maintenance) status.push(t('nodeMaintenance'));
    if (!status.length && n.version) status.push(t(latest ? 'nodeUpdateCurrent' : 'nodeUpdateNoRelease'));
    const fault = ['nodeOffline','nodeVpn','nodeOnlyTcp','nodeCertificate'].includes(state);
    row(n.name,n.host,n.version,status.join(' · '),fault ? 'warning' : phase,n.status === 'ready' ? n.capacity : null,65,n);
  }
  const list = $('#fleet81-list');
  const html = rows.join('') || `<li class="muted">${e(t('nodeEmpty'))}</li>`;
  if (list.innerHTML !== html) list.innerHTML = html;
  $('#fleet81-batch').hidden = !ready;
}
$('#fleet81').ontoggle = renderFleet81;
$('#fleet81-find').oninput = $('#fleet81-outdated').onchange = renderFleet81;
$('#fleet81-batch').onclick = () => $('#node-batch-open').click();

function renderNodes(reset = false, fresh = false) {
  if (!nodeRouting) return;
  renderSystemCompatibility(nodeRouting);
  renderFleet81();
  const form = $('#node-route-form');
  for (const [slot, placeholder] of [['active', 'nodeLocal'], ['standby', 'nodeNoStandby']]) {
    const select = form.elements[slot];
    const selected = reset || !select.options.length ? nodeRouting[slot] : select.value;
    const options = [new Option(t(placeholder), '')];
    if (!nodeRouting.local_route_blocked) options.unshift(new Option(t('tunnelLocal'), 'local'));
    for (const [id, endpoint] of Object.entries(nodeRouting.tunnels || {})) {
      options.push(new Option(`${t('tunnelTitle')} · ${endpoint.host}`, id));
    }
    for (const node of nodeRouting.nodes) {
      if (node.route_blocked || node.private) continue;
      const option = new Option(nodeTitle(node), node.id);
      option.disabled = (node.status !== 'ready' || node.maintenance) && nodeRouting[slot] !== node.id;
      options.push(option);
    }
    select.replaceChildren(...options);
    select.value = options.some(option => option.value === selected && !option.disabled) ? selected : nodeRouting[slot];
  }
  $('#promote-node').disabled = !availableStandby(nodeRouting.standby);
  const balance = $('#profile-balance');
  balance.checked = nodeRouting.profile_balance === true;
  balance.disabled = nodeMutation;
  const auto = $('#node-auto');
  $('#node-failover').hidden = !nodeRouting.nodes.length;
  auto.checked = Boolean(nodeRouting.auto_failover);
  const guide = $('#node-auto-guide');
  const pair = [nodeRouting.active,nodeRouting.standby].map(registeredNode);
  guide.hidden = !nodeRouting.nodes.length;
  guide.textContent = t(auto.checked ? 'nodeAutoOnce' : pair[0] && pair[1] && pair[0] !== pair[1] &&
    pair.every(n => n.status === 'ready' && !n.maintenance && !n.private && !n.route_blocked && !activeNodeChange(n))
      ? 'nodeAutoReady97' : 'node_failover_required');
  const routeName = slot => Array.from(form.elements[slot].options)
    .find(option => option.value === (nodeRouting[slot] || ''))?.textContent || '—';
  $('#general-summary').textContent = [
    t('active') + ' · ' + routeName('active'), t('backup') + ' · ' + routeName('standby'),
    t(auto.checked ? 'generalOn86' : 'generalOff86')].join('\n');
  const recent = nodeRouting.last_failover, last = $('#node-auto-last');
  last.hidden = !recent?.at;
  if (!last.hidden) last.textContent = [t('nodeAutoLast'),dateText(recent.at,{dateStyle:'short',timeStyle:'short'}),
    [recent.from,recent.to].map(id => registeredNode(id)?.name || id).join(' → ')].join(' · ');
  $('#node-batch-open').hidden = !nodeRouting.nodes.some(n => nodeEligible(n,updateInfo?.latest));
  // The installation dialog must also receive updates for a filtered or paginated node.
  renderNodeSetup?.(fresh);
  renderTunnelCards();
}

function nodeCard90(node) {
  const bytes = n => Number.isFinite(n) ? trafficText(n) : '—';
  const rate = n => Number.isFinite(n) ? speedText(n * 8 / 1e6,customerFormats().decimal) : '—';
  const percent = n => new Intl.NumberFormat(locale(), {style:'percent',maximumFractionDigits:1}).format(n/100);
  const e = escapeHtml;
  const label = key => e(t(key));
  const id = e(node.id), name = e(node.name);
  const role = nodeRouting.active === node.id ? t('active') : nodeRouting.standby === node.id ? t('backup') : '';
  const certificate = node.certificate_expires ? dateText(node.certificate_expires,{dateStyle:'medium'}) : '—';
  const lastSeen = node.last_seen ? dateText(node.last_seen,{dateStyle:'medium',timeStyle:'short'}) : '—';
  const stats = node.telemetry;
  const ramPercent = stats?.memory_used != null && stats.memory_total > 0 ? 100*stats.memory_used/stats.memory_total : null;
  const keyLabel = node.can_recover_key ? 'nodeRecover' : node.has_key ? 'nodeReveal' : 'nodeKeyWaiting';
  const latest = updateInfo?.latest;
  const {phase, text:updateLabel} = nodeUpdateReport(node);
  const queued = phase === 'queued' || phase === 'running' || phase === 'verifying';
  const available = isNodeUpdateAvailable(node.version, latest);
  const pending = node.status === 'pending';
  const connected = !pending && node.status !== 'offline';
  const releaseText = available ? fill('nodeUpdateAvailable', { version:latest })
    : t(latest ? 'nodeUpdateCurrent' : 'nodeUpdateNoRelease');
  const metric = (key,n,scope) => `<div><dt>${label(key)}</dt><dd>${scope
    ? `<button type="button" class="gateway-online-link" data-node-scope="${scope}" aria-label="${label(key)} · ${name}">${e(n ?? '—')} ›</button>`
    : e(n ?? '—')}</dd></div>`;
  const mayRemove = !nodeRemovalReview(node).blocked;
  const sample = node.capacity;
  const fresh = connected && nodeSampleFresh(node.last_seen);
  const free = nodeFreeSlots(node);
  const current = free !== null || (legacyNodeCapacity(node) && nodeCapacityCurrent90(sample, 65));
  const reportKey = nodeReportKey(node);
  const listener = key => !fresh || typeof node.listeners?.[key] !== 'boolean' ? t('unknown') :
    t(node.listeners[key] ? 'testOk' : 'testFail');
  const statusText = t(reportKey);
  const confirmed = reportKey === 'nodeReady';
  const missing = reportKey === 'nodeLimitedReport' || reportKey === 'nodeUnknownPorts';
  const dot = node.maintenance || pending || (connected && !fresh) || missing
    ? 'unconfirmed' : confirmed ? 'online' : 'offline';
  return `<article class="node-card" data-node="${id}" data-server-key="node:${id}" aria-label="${e(nodeTitle(node))}">
    <header class="node-card-head">
      <div class="gateway-identity">
        <div class="gateway-title">
          ${node.pinned ? `<span class="gateway-pin" role="img" aria-label="${label('cardPinned')}">${customerActionIcon('pin')}</span>` : ''}
          ${serverDot90(dot, node.maintenance ? t('nodeMaintenance') : statusText)}
          <strong>${name}</strong>
          <span class="server-type is-node">${label('newNodeType88')}</span>
        </div>
        <small class="gateway-domain">${e(node.host)}${node.port === 443 ? '' : ':' + e(node.port)}</small>
        ${serverTime90(node)}
      </div>
      <button type="button" class="gateway-icon" data-node-options="${id}" aria-label="${label('nodeOptions')} · ${name}" title="${label('nodeOptions')}">${customerActionIcon('pencil')}</button>
    </header>
    ${!confirmed || node.maintenance ? `<strong class="node-status">${e(node.maintenance ? t('nodeMaintenance') : statusText)}</strong>` : ''}
    ${reportKey === 'nodeLimitedReport' && !node.maintenance ? `<small class="node-report-help muted">${label('nodeReportHelp')}</small>` : ''}
    ${node.usage_pending ? `<p class="notice warning node-usage-pending">${label('nodeUsagePending')}</p>` : ''}
    ${node.change ? `<p class="node-step">${e(node.change.host)} · ${e(nodeStatusText(node.change.status))}</p>` : ''}
    ${node.status === 'certificate' ? `<p class="notice warning">${label('nodeTlsHelp')}</p>` : ''}
    ${pending && !node.change ? `<p class="muted node-metrics-note">${label('nodeResume')}</p>` : ''}
    ${!pending || node.count ? `<dl class="node-counts">
      ${metric('tunnelAssignedCount',node.count,'assigned')}
      ${metric('tunnelOnlineCount',node.online,'online')}
      ${metric('tunnelSessionsCount',stats?.sessions)}
    </dl>` : ''}
    <details class="server-tools node-tools" data-tools="${id}">
      ${serverTools90(name, current ? sample.used : null, current ? sample.limit : null, true)}
      <div class="server-actions">
        <div class="node-visibility">
          <button type="button" class="text-button" data-node-scope="private">${label(node.private ? 'nodePrivate' : 'nodeShared')} ›</button>
          ${role ? `<span class="node-role">${e(role)}</span>` : ''}
          <span class="node-status">${e(statusText)}</span>
        </div>
        <div class="node-actions node-main-actions">
          ${node.status === 'ready' && !node.maintenance && !activeNodeChange(node) ? `<button type="button" class="button ghost move-here" data-move-node="${id}" aria-haspopup="dialog">${label('moveHere86')}</button>` : ''}
          ${conversionButton('node', node)}
          ${pending || node.change ? `<button type="button" class="button primary" data-node-setup>${label('nodeContinue')}</button>` : ''}
          ${!pending || node.count ? `<button type="button" class="button ghost" data-node-scope="assigned">${label('customers')}</button>
            <button type="button" class="button primary" data-node-scope="${node.count ? 'transfer' : 'add'}">${label(node.count ? 'nodeBulk' : 'nodeAddMember')}</button>` : ''}
        </div>
        ${node.version ? `<div class="node-update-row">
          <div><strong>${label('nodeVersion')} v${e(node.version)}</strong>
            ${!connected || available || !updateLabel || phase === 'installed' || phase === 'historical' ? `<small class="muted">${e(connected ? releaseText : t('nodeOffline'))}</small>` : ''}
            ${updateLabel ? `<span class="node-update-status" data-phase="${e(phase)}" role="status">${e(updateLabel)}</span>` : ''}
          </div>
          ${available ? `<button type="button" class="button ghost" data-node-update="${id}" ${queued || !connected || activeNodeChange(node) || aligningEngine(node) ? 'disabled' : ''}>${label('nodeUpdate')}</button>` : ''}
        </div>` : connected ? `<p class="muted node-metrics-note">${label('nodeUpdateBootstrap')}</p>` : ''}
        ${pending ? '' : nodeEngineCard(node, connected && (fresh || !Object.hasOwn(node, 'last_seen')))}
        ${pending ? '' : `<small class="node-form-status muted">${label('nodeLoginForm')} · ${e(fresh ? nodeFormText(node) : t('unknown'))}</small>`}
        ${pending ? '' : `<dl class="node-metrics">
          ${metric('nodeTcpCheck',listener('tcp'))}${metric('testUdp',listener('udp'))}
          ${metric('nodeConfigured',fresh ? node.client_limit : null)}${metric('nodePool',fresh ? node.pool_slots ?? t('unknown') : null)}
          ${metric('nodeFreeNow',free)}${metric('nodePeakFree',free !== null ? sample.spare : null)}
          ${metric('monitorToday',bytes(node.daily))}${metric('monitorMonth',bytes(node.monthly))}
          ${metric('speedDownload',rate(node.down_bps))}${metric('speedUpload',rate(node.up_bps))}
          ${metric('nodeTraffic',bytes(stats?.traffic))}${metric('nodeRam',ramPercent == null ? '—' : percent(ramPercent) + ' · ' + bytes(stats.memory_used) + ' / ' + bytes(stats.memory_total))}
          ${metric('nodeCpu',stats?.cpu == null ? '—' : percent(stats.cpu))}
          <div><dt>DTLS / TLS</dt><dd>${e(node.dtls ?? '—')} / ${e(node.tls ?? '—')}</dd></div>
        </dl>`}
        ${connected && node.video_window ? `<div class="node-metrics-note">
          <strong>${label('nodeVideoGaps')}</strong><br>
          ${e(fill('nodeVideoSummary',node.video_window))}
          ${node.video_window.events || node.video_window.active ? `<br><small class="muted">${label('nodeVideoHelp')}</small>` : ''}
        </div>` : ''}
        <div class="node-card-foot">
          <dl>${metric('nodeLastSeen',lastSeen)}${metric('nodeCertExpiry',certificate)}</dl>
          ${node.ip ? `<span class="muted">IPv4 · ${e(node.ip)}</span>` : ''}
          <div class="node-actions">
            ${!pending && !node.change ? `<button type="button" class="button ghost" data-node-setup>${label('nodeAddress')}</button>` : ''}
            <button type="button" class="button ghost" data-node-test="${id}">${label('nodeTest')}</button>
            <button type="button" class="button ghost node-eye" data-node-key="${id}" title="${label(keyLabel)}" aria-label="${label(keyLabel)}" ${node.has_key || node.can_recover_key ? '' : 'disabled'}>
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6Z"/><circle cx="12" cy="12" r="2.5"/></svg>
            </button>
            ${mayRemove ? `<button type="button" class="button danger" data-remove-node="${id}">${label('delete')}</button>` : `<small class="muted">${label('nodeRemovalUnavailable')}</small>`}
          </div>
        </div>
      </div>
    </details>
  </article>`;
}

let tunnel = null;
let tunnelSaving = false;
let tunnelWatched = null;
const tunnelWatchedRemovals = new Set();
let tunnelGateway = null;
let tunnelGateways = [];
let tunnelRequest = null;
let tunnelRead = null;
let tunnelError = '';

const tunnelErrors = { peer:'tunnelPeer', peer_config:'tunnelPeerConfig', wireguard:'tunnelHandshake', route:'tunnelRouteDetails', tls:'tunnelTls',
  public_handshake:'probeConnectionDetail', public_timeout:'probeConnectionDetail', public_expired:'probeExpiredDetail',
  public_name:'probeNameDetail', public_banned:'probeBannedDetail',
  firewall:'tunnelFirewall', hub_cert:'tunnelHubCertificateError', hub_install:'tunnelHubCertificateInstallError',
  dns:'tunnelDns', public_tcp:'tunnelPublicTcp', public_tls:'tunnelPublicTls', public:'tunnelPublic' };
const tunnelStages = ['queued', 'gateway', 'public', 'certificate'];

function tunnelName(target) {
  return target === 'local' ? t('tunnelLocal') : nodeRouting?.nodes.find(node => node.id === target)?.name || t('tunnelDirectNow');
}

function renderTunnelFeedback() {
  const metric = tunnelMetrics.get(tunnel?.domain);
  const offline = tunnel?.phase === 'complete' && tunnel.applied?.target
    && (!tunnel.connected || metric?.connected === false || metric?.wireguard === false);
  const phase = tunnelSaving ? 'saving' : tunnelError ? 'failed' : offline ? 'unconfirmed' : tunnel?.phase || 'idle';
  const pending = tunnelStages.includes(phase);
  const failed = phase === 'failed' || phase === 'unconfirmed';
  const route = tunnel?.applied;
  const desired = tunnel?.desired;
  const retrying = phase === 'failed' && !tunnelError && tunnel?.probe_retry && tunnel.connected;
  const probe = !tunnelError && phase === 'failed' && tunnel?.mode === 'automatic' && probeLabels[tunnel.error];
  const diagnosis = probe === 'probeTimeout' && timeoutDiagnosis(tunnel);
  const title = retrying ? 'probeRetry' : diagnosis ? 'probeTimeoutBadge' : probe ? probe : offline && phase === 'unconfirmed' ? (metric?.wireguard === false ? 'tunnelWgDown' : 'tunnelSyncOff')
    : tunnel?.removing && failed ? 'tunnelRemoveFailed' : tunnel?.removing && pending ? 'tunnelRemoving'
    : { saving:'tunnelSaving', queued:'tunnelQueued', gateway:'tunnelGatewayCheck', public:'tunnelPublicCheck', certificate:'tunnelCertificatePending',
    complete:route?.target ? 'tunnelDone' : 'tunnelOffDone', failed:'tunnelFailed', unconfirmed:'tunnelUnconfirmed',
    idle:!tunnel ? 'loading' : !tunnel.domain ? 'tunnelNotConfigured' : tunnel.connected ? 'tunnelReady' : 'tunnelWaiting' }[phase];
  const detail = tunnelError || (tunnel?.error && phase === 'failed'
    ? (retrying ? t(tunnel.error === 'public_timeout' ? 'probeTimeoutRetry' : probe || 'probeNetwork') + ' · ' + t('probePaused')
      : diagnosis ? diagnosis + ' ' + t('probePaused')
      : t(tunnel.error === 'dns' && tunnel.mode === 'automatic' ? 'probeDnsDetail' : tunnelErrors[tunnel.error] || 'tunnelFailed'))
    : tunnel?.removing && phase === 'unconfirmed' ? t('tunnelRemoveWait')
    : phase === 'complete' && route?.target ? t(selectedPrivate() ? 'tunnelAccessHint'
      : nodeRouting?.active === `tunnel:${tunnel.domain}` ? 'tunnelDoneDetails'
      : tunnel.mode === 'automatic' ? 'tunnelChooseAccess' : 'tunnelSelectDetails')
    : offline ? t(metric?.wireguard === false ? 'tunnelHandshake' : 'tunnelWaiting')
    : phase === 'unconfirmed' ? t(tunnel.connected ? 'tunnelUnconfirmedDetails' : 'tunnelWaiting')
    : '');
  $('#tunnel-feedback').hidden = Boolean(tunnel && !tunnel.domain && phase === 'idle');
  $('#tunnel-feedback').dataset.phase = retrying ? 'retry' : phase;
  const heading = $('#tunnel-state');
  const message = $('#tunnel-detail');
  if (heading.textContent !== t(title)) heading.textContent = t(title);
  if (message.textContent !== detail) message.textContent = detail;
  message.hidden = !detail;
  const badge = $('#tunnel-summary-state');
  badge.hidden = !tunnel?.domain;
  badge.dataset.phase = retrying ? 'retry' : failed ? phase : pending || tunnelSaving ? 'pending' : route?.target ? 'active' : 'idle';
  badge.textContent = t(title === 'probeTimeout' ? 'probeTimeoutBadge'
    : failed || tunnel?.removing ? title : pending || tunnelSaving ? 'tunnelTesting' : route?.target ? 'active' : 'tunnelDirectNow');
  $('#tunnel-endpoints').hidden = !tunnel?.domain;
  const live = tunnel?.applied?.domain || tunnel?.domain || '';
  const domainPending = tunnel?.mode === 'automatic' && live && desired?.domain && desired.domain !== live;
  $('#tunnel-domain').textContent = domainPending ? `${live} → ${desired.domain}` : live;
  const change = $('#tunnel-change-domain');
  change.hidden = tunnel?.mode !== 'automatic' || !tunnel?.applied?.target || Boolean(tunnel?.removing || tunnel?.replacement_ip);
  change.disabled = tunnelSaving || keyBusy;
  change.textContent = t(domainPending ? 'gatewayUndo' : 'gatewayRename');
  $('#tunnel-current-exit').textContent = tunnelName(route?.target);

  const certificateSetup = $('#tunnel-certificate-setup');
  certificateSetup.hidden = tunnel?.mode === 'automatic' || !['tls', 'public_tls'].includes(tunnel?.error) || !desired?.target || Boolean(tunnel?.removing);
  if (!certificateSetup.hidden) {
    $('#tunnel-certificate-hint').textContent = fill('tunnelCertificateHint', {name:tunnelName(desired.target)});
  }

  const steps = $('#tunnel-steps');
  steps.hidden = !desired || !desired.target;
  const gateway = tunnel?.progress?.gateway_applied_at ? 2 : 1;
  for (const [index, item] of [...steps.children].entries()) {
    item.dataset.state = phase === 'complete' || index < gateway ? 'done'
      : index === gateway ? failed && !retrying ? 'failed' : 'current' : 'waiting';
    if (item.dataset.state === 'current') item.setAttribute('aria-current', 'step');
    else item.removeAttribute('aria-current');
  }
  if (!tunnelWatched || tunnelWatched !== desired?.id) return;
  if (phase === 'complete' || (failed && !retrying)) {
    tunnelWatched = null;
    toast(t(title), failed);
  }
}

function canReplaceGateway() {
  return tunnel?.mode === 'automatic' && tunnel.public_ip && tunnel.registration && !tunnel.removing
    && tunnel.applied?.target === 'local' && tunnel.applied.domain === tunnel.desired?.domain;
}

function renderGatewayReplacement(busy) {
  const form = $('#tunnel-replace-form');
  const edit = $('#tunnel-replace');
  const pending = tunnel?.replacement_ip;
  const registered = tunnel?.mode === 'automatic' && tunnel.public_ip;
  $('#tunnel-ip-row').hidden = !registered;
  $('#tunnel-current-ip').textContent = registered || '';
  edit.hidden = !canReplaceGateway() || Boolean(pending);
  $('#tunnel-replacement').hidden = !pending;
  // Keep the draft across heartbeats, but never carry it to another enrollment.
  const identity = JSON.stringify([tunnel?.domain, tunnel?.registration, pending]);
  if (form.dataset.identity !== identity) {
    form.dataset.identity = identity;
    form.reset();
    edit.open = false;
    $('#tunnel-replace-error').hidden = true;
  }
  if (pending) {
    $('#tunnel-replacement-state').textContent = fill('gatewayWaitingVps', {ip:pending});
    $('#tunnel-replacement-help').textContent = fill('gatewaySetupHelp', {
      time:dateText(tunnel.replacement_expires_at, {dateStyle:'short', timeStyle:'short'})
    });
    $('#tunnel-replace-cancel').disabled = busy;
  }
  if (edit.hidden) return;
  const reinstall = form.elements.mode.value === 'vps';
  $('#tunnel-replace-hint').textContent = fill('gatewayIpHint', {name:tunnel.applied.domain});
  $('#tunnel-replace-mode').textContent = t(reinstall ? 'gatewayVpsPorts' : 'gatewayIpConfirm');
  $('#tunnel-replace-submit').textContent = t(reinstall ? 'gatewayStageVps' : 'gatewayChangeIp');
  for (const field of form.elements) field.disabled = busy;
}

function retirementPlan() {
  const policy = cachedState?.tunnel_policy;
  const gateway = policy?.gateways?.find(row => row.id === tunnel?.domain && row.managed);
  if (!gateway) return null;
  const users = cachedState.users || [];
  const direct = users.filter(row => !row.tunnel_all && assignedIds(row).includes(gateway.id)).length;
  const wildcard = users.filter(row => row.tunnel_all).length;
  const only = wildcard && !policy.gateways.some(g => g.id !== gateway.id && g.eligible);
  const stale = !policy.revision || gateway.count !== direct + (gateway.eligible ? wildcard : 0);
  const notes = [];
  if (stale) notes.push(t('tunnel_changed'));
  else if (tunnel.replacement_ip) notes.push(t('sourceReplace'));
  else {
    if (direct) notes.push(fill('sourceBlocked', {count:direct}));
    else if (!only) notes.push(t('sourceClear'));
    if (wildcard) notes.push(only ? t('sourceWildLast') : fill('sourceWildKeep', {count:wildcard}));
    if (policy.default === gateway.id) notes.push(t('sourceDefault'));
  }
  return {revision:policy.revision, message:notes.join(' '),
    empty:!stale && gateway.count > 0 && Boolean(direct || only),
    retire:!stale && !direct && !only && !tunnel.replacement_ip && !tunnel.removing};
}

function renderTunnel() {
  renderTunnelFeedback();
  const busy = tunnelSaving || keyBusy;
  renderGatewayReplacement(busy);
  lockServerSetup(busy || nodeMutation);
  $('#cancel-tunnel-enroll').disabled = busy;
  for (const button of document.querySelectorAll('[data-tunnel-id]')) button.disabled = busy;
  $('#tunnel-summary-title').textContent = t(tunnelGateway === '' && $('#tunnel-settings').open ? 'tunnelAdd' : 'tunnelOptions');
  $('#tunnel-route').hidden = !tunnel?.domain;
  $('#tunnel-enroll').hidden = !tunnel || !!tunnel.domain;
  const gatewayPicker = $('#tunnel-gateway');
  $('#tunnel-gateway-picker').hidden = !tunnelGateways.length || tunnelGateway === '' || !!$('#tunnel-settings').closest('.tunnel-card-slot');
  const aliases = new Map((cachedState?.tunnel_policy?.gateways || []).map(g => [g.id,g.alias]));
  const choices = tunnelGateways.map(({domain, published, removing}) => {
    const label = gatewayLabel({domain:published || domain, alias:aliases.get(domain)});
    return [domain, removing ? `${label} · ${t('tunnelRemovalLabel')}` : label];
  });
  choices.push(['', t('tunnelAdd')]);
  const pickerSignature = JSON.stringify(choices);
  if (gatewayPicker.dataset.options !== pickerSignature) {
    gatewayPicker.replaceChildren(...choices.map(([value, name]) => new Option(name, value)));
    gatewayPicker.dataset.options = pickerSignature;
  }
  gatewayPicker.value = tunnelGateway || '';
  gatewayPicker.disabled = busy;
  if (!tunnel) return;
  const enrollment = $('#tunnel-enroll');
  const automatic = enrollment.elements.mode.value === 'automatic';
  for (const field of enrollment.querySelectorAll('input,select')) field.disabled = busy;
  $('#tunnel-hub-setup').hidden = !automatic || Boolean(tunnel.hub_ready);
  $('#tunnel-public-ip').hidden = !automatic;
  enrollment.elements.public_ip.required = automatic;
  enrollment.querySelector('button[type="submit"]').disabled = tunnelSaving || (automatic && !tunnel.hub_ready);
  const form = $('#tunnel-route');
  if (!tunnel.domain) return;
  const plan = retirementPlan();
  const managed = Boolean(plan);
  $('#gateway-install-help').hidden = Boolean(tunnel.applied || tunnel.removing);
  $('#tunnel-retirement').hidden = $('#tunnel-locked').hidden = !managed;
  $('#tunnel-locked').textContent = plan?.message || '';
  $('#tunnel-empty').hidden = !plan?.empty;
  $('#tunnel-empty').disabled = busy || !cachedState?.tunnel_policy?.hook_ready;
  $('#tunnel-retire').hidden = !plan?.retire;
  $('#tunnel-retire').disabled = busy || !tunnel.registration;
  $('#tunnel-removal').hidden = managed || Boolean(tunnel.replacement_ip);
  if ($('#tunnel-removal').hidden) $('#tunnel-removal').open = false;
  const target = form.elements.target;
  const initial = form.dataset.gateway !== tunnel.domain;
  form.dataset.gateway = tunnel.domain;
  const selected = initial ? tunnel.desired?.target || '' : target.value;
  const options = [['', t('tunnelDirect')], ['local', t('tunnelLocal')]];
  for (const node of nodeRouting?.nodes || []) options.push([node.id, nodeTitle(node)]);
  const signature = JSON.stringify(options);
  if (target.dataset.options !== signature) {
    target.replaceChildren(...options.map(([value, name]) => new Option(name, value)));
    target.dataset.options = signature;
  }
  target.value = options.some(([value]) => value === selected) ? selected : '';
  const address = form.elements.address;
  const publicKey = form.elements.public_key;
  const locked = busy || tunnel.removing;
  const manual = tunnel.mode !== 'automatic';
  $('#tunnel-manual-route').hidden = !manual;
  address.required = manual && !!target.value;
  address.disabled = !target.value || locked;
  target.disabled = locked;
  $('#tunnel-exit-key').hidden = !manual || !target.value;
  $('#tunnel-exit-key-hint').textContent = t(tunnel.peer_config ? 'tunnelExitKeyHint' : 'tunnelExitKeyUpdate');
  publicKey.disabled = !target.value || locked || !tunnel.peer_config;
  if (initial) {
    address.value = tunnel.addresses?.[target.value] || '';
    publicKey.value = tunnel.desired?.public_key || '';
  }
  const button = $('#tunnel-apply');
  setBusy(button, tunnelSaving);
  button.hidden = !manual;
  button.disabled = locked || !tunnel.connected;
  $('#tunnel-remove').hidden = tunnel.removing;
  $('#tunnel-remove').disabled = locked || managed;
  $('#tunnel-force-remove').hidden = !tunnel.can_force_remove;
  $('#tunnel-force-remove').disabled = busy || managed;
  $('#tunnel-key-button').disabled = locked;
  $('#tunnel-copy-gateway').disabled = locked;
  const retry = ['failed','unconfirmed'].includes(tunnel.phase) && tunnel.desired?.target === target.value;
  button.textContent = t(tunnelSaving ? 'tunnelSaving' : retry ? 'tunnelRetry' : 'tunnelApply');
}

async function loadTunnel(manual = false) {
  if (tunnelSaving || tunnelRequest || (!manual && !$('#tunnel-settings').open && !tunnelWatched && !tunnelWatchedRemovals.size)) return;
  const button = $('#tunnel-refresh');
  if (manual) setBusy(button, true);
  const gateway = tunnelGateway;
  const version = tunnelRecheckVersion;
  const path = gateway === null ? '/api/tunnel' : `/api/tunnel?gateway=${encodeURIComponent(gateway)}`;
  const read = new AbortController();
  tunnelRead = read;
  tunnelRequest = api(path,'GET',undefined,{signal:read.signal});
  try {
    const result = await tunnelRequest;
    if (!read.signal.aborted && version === tunnelRecheckVersion && !tunnelSaving && gateway === tunnelGateway) {
      if (gateway !== null && result.domain && result.domain !== gateway) throw new Error(t('tunnel_changed'));
      const previous = tunnel;
      tunnel = result;
      if (gateway && !result.domain) closeInlineTunnel(false);
      if (result.domain && cachedState?.tunnel_editors?.[result.domain]) cachedState.tunnel_editors[result.domain] = result;
      if (previous?.replacement_ip && !result.replacement_ip && previous.domain === result.domain
          && previous.desired?.id !== result.desired?.id) tunnelWatched = result.desired?.id;
      tunnelGateways = result.gateways || [];
      tunnelGateway = result.domain || '';
      tunnelError = '';
      let removed = false;
      for (const domain of tunnelWatchedRemovals) {
        if (tunnelGateways.some(item => item.domain === domain)) continue;
        tunnelWatchedRemovals.delete(domain);
        removed = true;
      }
      if (removed) toast(t('tunnelRemoved'));
      renderTunnel();
      if (removed || (previous && previous.applied?.id !== tunnel.applied?.id)) {
        void loadNodes();
        void load();
      }
    }
  } catch (error) {
    if (!read.signal.aborted && version === tunnelRecheckVersion && gateway === tunnelGateway && (manual || !tunnel)) { tunnelError = error.message || t('tunnelLoadingError'); renderTunnel(); }
  } finally {
    if (tunnelRead === read) {
      tunnelRead = tunnelRequest = null;
      if (manual) setBusy(button, false);
    }
  }
}

async function showTunnelKey(key) {
  try { await copyText(key); toast(t('tunnelCopied')); }
  catch { await askAction({title:'nodeReveal', message:t('tunnelKeyHint'), confirmLabel:'done', copy:key}); }
}

let previousGateway = null;
const tunnelSettingsHome = document.createComment('tunnel-settings');
$('#tunnel-settings').before(tunnelSettingsHome);
let inlineOrigin = null;

function cancelTunnelRead() {
  if (!tunnelRead) return;
  tunnelRead.abort();
  tunnelRead = tunnelRequest = null;
  setBusy($('#tunnel-refresh'),false);
}

function closeInlineTunnel(restore = true) {
  const settings = $('#tunnel-settings');
  const slot = settings.closest('.tunnel-card-slot');
  if (!slot) return;
  const button = slot.querySelector('[data-tunnel-id]');
  cancelTunnelRead();
  settings.open = false;
  tunnelSettingsHome.after(settings);
  button.setAttribute('aria-expanded','false');
  if (restore) {
    button.focus({preventScroll:true});
    window.scrollBy({top:button.getBoundingClientRect().top - inlineOrigin,behavior:'instant'});
  }
  inlineOrigin = null;
}

async function selectTunnel(gateway, trigger = null) {
  if (tunnelSaving || keyBusy) return;
  const settings = $('#tunnel-settings');
  const slot = trigger?.closest('.tunnel-card-slot');
  if (slot?.contains(settings) && settings.open) return closeInlineTunnel();
  const origin = trigger?.getBoundingClientRect().top;
  closeInlineTunnel(false);
  setServerSetup(gateway === '' ? 'tunnel' : '');
  cancelTunnelRead();
  if (slot) {
    inlineOrigin = origin;
    slot.append(settings);
    trigger.setAttribute('aria-expanded','true');
    tunnelGateways = (cachedState?.tunnel_policy?.gateways || []).map(g => ({domain:g.id,published:g.domain}));
  }
  if (gateway === '' && tunnelGateway !== '') {
    previousGateway = tunnelGateway;
    $('#tunnel-enroll').reset();
  }
  tunnelGateway = gateway;
  tunnelWatched = null;
  // Show the enrollment-bound data already loaded with this card. A background
  // read verifies the selection; switching cards aborts only that GET.
  const editor = slot && cachedState?.tunnel_editors?.[gateway];
  tunnel = editor?.domain === gateway && editor.registration ? editor : null;
  tunnelError = '';
  $('#tunnel-removal').open = false;
  delete $('#tunnel-route').dataset.gateway;
  settings.open = true;
  renderTunnel();
  if (slot) {
    window.scrollBy({top:trigger.getBoundingClientRect().top - origin,behavior:'instant'});
    settings.querySelector('summary').scrollIntoView({block:'nearest',behavior:'instant'});
  } else if (gateway !== '') settings.scrollIntoView({block:'start'});
  await loadTunnel(!tunnel);
}

function lockServerSetup(busy) {
  for (const button of document.querySelectorAll('#add-server,#add-node,#add-tunnel,#cancel-node-add')) button.disabled = busy;
}
function setServerSetup(mode = '') {
  $('#server-setup').hidden = !mode;
  $('#add-server').setAttribute('aria-expanded', String(Boolean(mode)));
  $('#add-node').setAttribute('aria-pressed', String(mode === 'node'));
  $('#add-tunnel').setAttribute('aria-pressed', String(mode === 'tunnel'));
  $('#node-add-form').hidden = mode !== 'node';
  const settings = $('#tunnel-settings');
  settings.hidden = mode === 'node';
  if (!settings.closest('.tunnel-card-slot')) {
    if (mode === 'tunnel') $('#server-setup').after(settings);
    else if (settings.previousSibling !== tunnelSettingsHome) tunnelSettingsHome.after(settings);
  }
}
function finishServerSetup() {
  setServerSetup();
  $('#node-add-form').reset();
  if (tunnelGateway === '') {
    cancelTunnelRead();
    $('#tunnel-enroll').reset();
    $('#tunnel-settings').open = false;
    tunnelGateway = previousGateway;
    previousGateway = null;
    tunnel = null;
    tunnelError = '';
    renderTunnel();
  }
}
function cancelServerSetup() {
  if (tunnelSaving || keyBusy || nodeMutation) return;
  finishServerSetup();
  $('#add-server').focus();
}
$('#add-server').onclick = () => {
  if (!$('#server-setup').hidden) return cancelServerSetup();
  setServerSetup('choose');
  $('#add-tunnel').focus();
};
$('#add-node').onclick = () => {
  closeInlineTunnel(false);
  if (tunnelGateway === '') cancelTunnelRead();
  $('#tunnel-settings').open = false;
  setServerSetup('node');
};
$('#add-tunnel').onclick = () => selectTunnel('');
$('#cancel-node-add').onclick = $('#cancel-tunnel-enroll').onclick = cancelServerSetup;
$('#tunnel-settings').addEventListener('toggle', () => {
  if (!$('#tunnel-settings').open) closeInlineTunnel();
  renderTunnel();
  if ($('#tunnel-settings').open) void loadTunnel();
});
$('#tunnel-refresh').onclick = () => loadTunnel(true);
$('#tunnel-gateway').onchange = event => selectTunnel(event.target.value);
$('#tunnel-route').elements.target.onchange = (event) => {
  const { address, public_key: publicKey } = $('#tunnel-route').elements;
  address.value = tunnel?.addresses?.[event.target.value] || '';
  publicKey.value = tunnel?.desired?.target === event.target.value ? tunnel.desired.public_key || '' : '';
  renderTunnel();
};
$('#tunnel-enroll').elements.mode.onchange = renderTunnel;
$('#tunnel-hub-refresh').onclick = () => loadTunnel(true);

function installerCommand(option) {
  const ref = 'v' + shownVersion;
  const script = '/root/userrtm-install.sh';
  return `curl -fsSLo ${script} https://raw.githubusercontent.com/userrtm/userrtm-anyconnect-panel/${ref}/install.sh && USERRTM_INSTALL_REF=${ref} bash ${script} ${option}`;
}

async function copyTunnelInstaller(option, title) {
  if (!/^\d+\.\d+\.\d+$/.test(shownVersion)) return toast(t('nodeUpdateNoRelease'), true);
  const command = installerCommand(option);
  try { await copyText(command); toast(t('tunnelInstallerCopied')); }
  catch { await askAction({title, confirmLabel:'done', copy:command}); }
}

$('#tunnel-copy-hub').onclick = () => copyTunnelInstaller('--tunnel-hub', 'tunnelHubCopy');
$('#tunnel-copy-gateway').onclick = () => copyTunnelInstaller(`--gateway '${location.origin}'`, 'tunnelGatewayCopy');
$('#tunnel-enroll').onsubmit = async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  if (tunnelSaving || keyBusy || !tunnel || tunnel.domain || tunnelGateway !== '') return;
  const button = form.querySelector('button[type="submit"]');
  const automatic = form.elements.mode.value === 'automatic';
  const payload = {
    domain:form.elements.domain.value.trim(), automatic,
    public_ip:automatic ? form.elements.public_ip.value.trim() : ''
  };
  if (automatic && !tunnel.hub_ready) return;
  tunnelSaving = true;
  tunnelError = '';
  setBusy(button, true);
  renderTunnel();
  let result;
  try {
    if (tunnelRequest) await tunnelRequest.catch(() => {});
    result = await api('/api/tunnel/enroll','POST',payload);
    cardSearch.value = '';
    cardOrder.value = 'recent';
    tunnelGateway = result.domain;
    previousGateway = null;
    finishServerSetup();
    serverPage = 1;
    tunnel = null;
    form.reset();
    toast(t('tunnelRegistered'));
  } catch (error) { tunnelError = error.message; toast(error.message, true); }
  finally { tunnelSaving = false; setBusy(button, false); renderTunnel(); }
  if (result) {
    void loadTunnel(true);
    void load();
    void loadNodes();
    await askAction({title:'tunnelRegistered', message:result.domain + ' · ' + t('tunnelKeyHint'), confirmLabel:'done', copy:result.key});
  }
};

function tunnelIdentity() {
  return {gateway:tunnelGateway, ...(tunnel?.registration ? {registration:tunnel.registration} : {})};
}
function stillSelected(identity) {
  return identity.gateway && identity.gateway === tunnelGateway && identity.gateway === tunnel?.domain
    && identity.registration === tunnel.registration;
}

async function replaceGateway(mode) {
  if (tunnelSaving || keyBusy || !canReplaceGateway()) return;
  const cancel = mode === 'cancel';
  if (cancel !== Boolean(tunnel.replacement_ip)) return;
  const identity = tunnelIdentity();
  const ip = cancel ? tunnel.replacement_ip : $('#tunnel-replace-form').elements.public_ip.value.trim();
  const errorBox = $('#tunnel-replace-error');
  errorBox.hidden = true;
  const title = {ip:'gatewayChangeIp', vps:'gatewayStageVps', cancel:'gatewayCancelVps'}[mode];
  const hint = {ip:'gatewayIpConfirm', vps:'gatewayStageConfirm', cancel:'gatewayCancelConfirm'}[mode];
  const address = cancel ? ip : tunnel.public_ip + ' → ' + ip;
  const message = tunnel.applied.domain + ' · ' + address + '\n' + t(hint);
  if (!await askAction({title, message, confirmLabel:title, danger:cancel})) return;
  if (!stillSelected(identity) || !canReplaceGateway() || tunnelSaving || keyBusy) return toast(t('tunnel_changed'), true);
  tunnelSaving = true;
  tunnelError = '';
  renderTunnel();
  let result;
  try {
    if (tunnelRequest) await tunnelRequest.catch(() => {});
    result = await api('/api/tunnel/replace', 'POST', {...identity, mode, public_ip:ip});
    tunnel = result.status;
    tunnelWatched = mode === 'ip' ? tunnel.desired.id : null;
    if (!result.key) toast(t('gatewaySettingsEvent'));
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.hidden = false;
    toast(error.message, true);
  } finally { tunnelSaving = false; renderTunnel(); }
  // The key stays out of the installation command and the saved form.
  if (result?.key) await askAction({title:'nodeReveal', message:t('tunnelKeyHint'), confirmLabel:'done', copy:result.key});
  await loadTunnel(true);
  if (result) void loadNodes();
}

$('#tunnel-replace-form').oninput = () => { $('#tunnel-replace-error').hidden = true; };
$('#tunnel-replace-form').elements.mode.onchange = () => renderGatewayReplacement(tunnelSaving || keyBusy);
$('#tunnel-replace-form').onsubmit = event => {
  event.preventDefault();
  return replaceGateway(event.currentTarget.elements.mode.value);
};
$('#tunnel-replace-cancel').onclick = () => replaceGateway('cancel');

$('#tunnel-key-button').onclick = async () => {
  if (!tunnel?.domain || tunnelSaving || keyBusy || tunnel.removing) return;
  const identity = tunnelIdentity();
  keyBusy = true;
  renderTunnel();
  try {
    const {key} = await api('/api/tunnel/key','POST',identity);
    if (!stillSelected(identity)) return toast(t('tunnel_changed'), true);
    await showTunnelKey(key);
  } catch (error) { toast(error.message, true); }
  finally { keyBusy = false; renderTunnel(); }
};
$('#tunnel-certificate-copy').onclick = async () => {
  const domain = tunnel?.domain || '';
  if (!/^[a-z0-9][a-z0-9.-]*$/i.test(domain)) return;
  await copyTunnelInstaller(`--tunnel-setup ${domain}`, 'tunnelCertificateCopy');
};
async function removeTunnel(force, retire = false) {
  if (tunnelSaving || keyBusy || !tunnel?.domain || tunnel.replacement_ip || (force ? !tunnel.can_force_remove : tunnel.removing)) return;
  const plan = retirementPlan();
  if (retire ? force || !plan?.retire || !tunnel.registration : selectedPrivate()) return;
  const identity = tunnelIdentity();
  const gateway = identity.gateway;
  const title = force ? 'tunnelForceRemove' : 'tunnelRemoveTitle';
  const message = (tunnel.applied?.domain || gateway) + ' · ' + t(force ? 'tunnelForceConfirm' : 'tunnelRemoveConfirm')
    + (retire ? '\n' + plan.message : '');
  if (!await askAction({title, message, confirmLabel:force ? 'tunnelForceRemove' : 'delete', danger:true})) return;
  const canRemove = () => {
    if (!stillSelected(identity) || tunnel.replacement_ip) return false;
    if (!retire) return !selectedPrivate() && (force ? tunnel.can_force_remove : !tunnel.removing);
    const updated = retirementPlan();
    return updated?.retire && updated.revision === plan.revision;
  };
  if (!canRemove() || tunnelSaving || keyBusy) return toast(t('tunnel_changed'), true);
  tunnelSaving = true;
  tunnelWatched = null;
  tunnelError = '';
  renderTunnel();
  try {
    if (tunnelRequest) await tunnelRequest.catch(() => {});
    if (!canRemove()) return toast(t('tunnel_changed'), true);
    const payload = {...identity,force};
    if (retire) Object.assign(payload, {retire:true, revision:plan.revision});
    ({status:tunnel} = await api('/api/tunnel/remove','POST',payload));
    if (tunnel.removing) {
      tunnelWatchedRemovals.add(gateway);
      toast(t('tunnelRemoving'));
    } else {
      tunnelWatchedRemovals.delete(gateway);
      toast(t('tunnelRemoved'));
    }
    if (retire) {
      await load();
      void loadNodes();
    }
  } catch (error) {
    tunnelError = retire && error.code === 'tunnel_required' ? t('sourceWildLast') : error.message;
    toast(tunnelError, true);
  }
  finally { tunnelSaving = false; renderTunnel(); }
  if (!tunnel?.domain) {
    await loadTunnel(true);
    void loadNodes();
    void load();
  }
}
$('#tunnel-change-domain').onclick = async () => {
  if (tunnelSaving || keyBusy || tunnel?.mode !== 'automatic' || !tunnel?.applied?.target || tunnel.removing || tunnel.replacement_ip) return;
  const identity = tunnelIdentity();
  const expected = tunnel.desired.id;
  const live = tunnel.applied.domain;
  const pending = live !== tunnel.desired.domain;
  const choice = pending
    ? await askAction({title:'gatewayUndo', message:fill('gatewayUndoHint',{name:live}), confirmLabel:'gatewayUndo'})
    : await askAction({title:'gatewayRename', message:t('gatewayRenameHint'), field:{type:'text'}});
  if (!choice) return;
  if (!stillSelected(identity) || expected !== tunnel.desired?.id) return toast(t('tunnel_changed'), true);
  const domain = pending ? live : choice.trim();
  if (!domain || (!pending && live === domain)) return;
  tunnelSaving = true;
  tunnelError = '';
  renderTunnel();
  try {
    if (tunnelRequest) await tunnelRequest.catch(() => {});
    ({status:tunnel} = await api('/api/tunnel/domain','POST',{...identity,domain,expected}));
    tunnelWatched = pending ? null : tunnel.desired.id;
  } catch (error) { tunnelError = error.message; toast(error.message, true); }
  finally { tunnelSaving = false; renderTunnel(); }
  await loadTunnel(true);
};
$('#tunnel-empty').onclick = () => {
  if (retirementPlan()?.empty) openTunnelAccess(undefined, undefined, tunnel.domain);
};
$('#tunnel-retire').onclick = () => removeTunnel(false, true);
$('#tunnel-remove').onclick = () => removeTunnel(false);
$('#tunnel-force-remove').onclick = () => removeTunnel(true);
$('#tunnel-route').onsubmit = async (event) => {
  event.preventDefault();
  if (tunnelSaving || keyBusy || !tunnel?.domain || tunnel.removing) return;
  const identity = tunnelIdentity();
  const form = event.currentTarget;
  const target = form.elements.target.value;
  const address = form.elements.address.value.trim();
  const public_key = form.elements.public_key.disabled ? '' : form.elements.public_key.value.trim();
  if (!await askAction({ title:'tunnelApply', message:(tunnel.applied?.domain || identity.gateway) + ' · ' + fill('tunnelConfirm',{name:tunnelName(target)}), confirmLabel:'tunnelApply' })) return;
  if (!stillSelected(identity)) return toast(t('tunnel_changed'), true);
  tunnelSaving = true;
  tunnelError = '';
  renderTunnel();
  try {
    if (tunnelRequest) await tunnelRequest.catch(() => {});
    const result = await api('/api/tunnel/route','POST',{...identity,target,address,public_key});
    tunnel = result.status;
    tunnelWatched = result.desired.id;
    if (tunnel.phase !== 'complete') toast(t('tunnelSaved'));
  } catch (error) { tunnelError = error.message; toast(error.message, true); }
  finally { tunnelSaving = false; renderTunnel(); }
};
function nodesVisible() {
  return !document.hidden && document.body.dataset.view === 'nodes';
}

async function refreshNodeView() {
  // Direct links to #nodes already fetch the customer list with /api/state.
  const syncAccounts = Boolean(cachedState);
  // Show health on the existing gateway cards first. Sequence the reads
  // so a slow refresh doesn't take both of the panel's default workers.
  const cards = Boolean(cachedState?.tunnel_policy?.gateways?.length);
  if (cards && nodesVisible()) {
    await loadTunnelMetrics();
    if (!nodesVisible() || nodeMutation) return;
  }
  try {
    const result = await api('/api/nodes');
    const fields = $('#node-route-form').elements;
    const savedSelection = nodeRouting && fields.active.value === nodeRouting.active && fields.standby.value === nodeRouting.standby;
    const changed = nodeRouting && nodeRouting.routing_revision !== result.routing_revision;
    if (changed && !savedSelection && $('#general-access').open) toast(t('node_changed'), true);
    nodeRouting = result;
    fleetReadAt = performance.now();
    renderNodes(savedSelection || changed,true);
  } catch (error) { toast(error.message, true); }
  if (!nodesVisible() || nodeMutation) return;
  if (syncAccounts && !presenceDialog.open) await syncCustomers();
  if (!nodesVisible() || nodeMutation) return;
  if (!cachedState || cachedState.tunnel_policy?.gateways?.length || (tunnel?.domain && $('#tunnel-settings').open)) {
    if (!cards) await loadTunnelMetrics();
  } else {
    tunnelMetrics.clear();
  }
  if (nodesVisible() && !nodeMutation) await loadTunnel();
}

function loadNodes() {
  if (nodeRequest || nodeMutation) return nodeRequest;
  const button = $('#refresh-nodes');
  setBusy(button, true);
  nextNodePoll = Date.now() + 12000;
  nodeRequest = refreshNodeView().finally(() => {
    nodeRequest = null;
    setBusy(button, false);
  });
  return nodeRequest;
}

function pollNodeView() {
  if (!nodesVisible() || nodeRequest || nodeMutation || tunnelRequest || tunnelSaving
      || checkingTunnel !== null || recoveringTunnel !== null) return;
  if ($('#fleet81').open && performance.now()-fleetReadAt > 12000) renderFleet81();
  if (Date.now() >= nextNodePoll) return loadNodes();
  // A settled gateway only needs the normal refresh. Track active changes
  // even when an operator collapses the settings while waiting for them.
  if (tunnelWatched || tunnelWatchedRemovals.size) return loadTunnel();
  if (!$('#tunnel-settings').open) return;
  const setup = !tunnel?.domain && !tunnel?.hub_ready && $('#tunnel-enroll').elements.mode.value === 'automatic';
  if (setup || (tunnel?.domain && (!tunnel.applied || tunnel.removing || tunnel.replacement_ip || tunnel.probe_retry || tunnelStages.includes(tunnel.phase)))) {
    return loadTunnel();
  }
}

async function updateNodes(button, action) {
  if (nodeMutation) return;
  nodeMutation = true;
  lockServerSetup(true);
  setBusy(button, true);
  try {
    if (nodeRequest) await nodeRequest.catch(() => {});
    await action();
  } catch (error) { toast(error.message, true); }
  finally { nodeMutation = false; lockServerSetup(tunnelSaving || keyBusy); setBusy(button, false); }
  await loadNodes();
}

async function saveNodeRouting(button, routing, routing_revision = nodeRouting?.routing_revision) {
  await updateNodes(button, async () => {
    nodeRouting = await api('/api/nodes/routing', 'POST', {...routing, routing_revision});
    fleetReadAt = performance.now();
    renderNodes(true);
    toast(t('nodeRoutingSaved'));
    await load();
  });
}

$('#refresh-nodes').onclick = () => {
  void loadNodes();
  void refreshUpdate(true, false);
};
$('#node-route-form').onsubmit = async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  if (nodeRouting) await saveNodeRouting(event.submitter, Object.fromEntries(new FormData(form)));
};
function availableStandby(id) {
  if (id === 'local' && !nodeRouting?.local_route_blocked) return {id, name:t('tunnelLocal')};
  if (nodeRouting?.tunnels?.[id]) return {id, name:nodeRouting.tunnels[id].host};
  return nodeRouting?.nodes.find(node => node.id === id && !node.private && !node.maintenance && !node.route_blocked && node.status === 'ready');
}

$('#promote-node').onclick = async (event) => {
  const button = event.currentTarget;
  const reviewed = nodeRouting?.routing_revision;
  const standby = availableStandby(nodeRouting?.standby);
  if (standby && await askAction({ title:'nodeFailover', message:fill('nodeConfirmFailover', { name:standby.name }), confirmLabel:'nodeFailover' })) {
    if (reviewed !== nodeRouting?.routing_revision || standby.id !== nodeRouting?.standby) return toast(t('node_changed'),true);
    const previous = availableStandby(nodeRouting.active);
    await saveNodeRouting(button, { active:standby.id, standby:previous?.id || '' }, reviewed);
  }
};
$('#node-add-form').onsubmit = async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  await updateNodes(event.submitter, async () => {
    const payload = {...Object.fromEntries(new FormData(form)), private:form.elements.private.checked};
    const created = await api('/api/nodes', 'POST', payload);
    finishServerSetup();
    cardSearch.value = '';
    cardOrder.value = 'recent';
    serverPage = 1;
    toast(t('nodeSaved'));
    if (created.id) openNodeSetup({...payload,id:created.id,status:'pending'});
  });
};
$('#copy-node-key').onclick = async () => {
  const field = $('#node-key');
  try { await copyText(field.value); toast(t('nodeCopied')); }
  catch (error) { field.select(); toast(error.message, true); }
};
$('#node-key-dialog').addEventListener('close', () => { $('#node-key').value = ''; });
$('#node-key-dialog form').onsubmit = (event) => {
  event.preventDefault();
  void closeModal($('#node-key-dialog'));
};
$('#tunnel-access-list').addEventListener('click', async event => {
  const buttonTarget = event.target.closest('button');
  if (!buttonTarget) return;
  const item = registeredNode(buttonTarget.closest('[data-node]')?.dataset.node);
  if (!item) return;
  if (buttonTarget.hasAttribute('data-move-node')) return openTunnelAccess(undefined, undefined, undefined, {node:item.id});
  if (buttonTarget.hasAttribute('data-convert-node')) return openServerConversion('node', item.id);
  if (buttonTarget.hasAttribute('data-node-options')) return openNodeSettings(item);
  if (buttonTarget.hasAttribute('data-node-setup')) return openNodeSetup(item);
  if (buttonTarget.dataset.nodeScope) return openNodeAccess({id:item.id,start:buttonTarget.dataset.nodeScope});
  if (buttonTarget.matches('[data-node-align],[data-node-align-wait],[data-node-align-cancel]')) {
    const wait = buttonTarget.hasAttribute('data-node-align-wait');
    const cancel = buttonTarget.hasAttribute('data-node-align-cancel');
    const key = cancel ? 'nodeAlignCancel' : wait ? 'nodeAlignWait' : 'nodeAlign';
    const build = engineTarget(item), ticket = engineWaitTicket(item);
    if (buttonTarget.dataset[key] !== item.id || (cancel ? !ticket : !build) ||
        (wait && item.engine_sync.phase !== 'busy')) return;
    const profile = nodeEngineProfile(item);
    const action = engineAction(profile);
    const title = cancel ? 'engineCancelWait' : wait ? 'engineWait' : action;
    const confirm = profile ? action + 'Confirm' : 'engineConfirm';
    const prompt = cancel ? t('engineCancelConfirm') : fill(wait ? 'engineWaitConfirm' : confirm,{build});
    const message = nodeTitle(item) + ' · ' + prompt;
    if (!await askAction({title,message,confirmLabel:cancel || wait || profile ? title : 'engineProceed'})) return;
    await updateNodes(buttonTarget, async () => {
      // The node list can refresh while the confirmation is open.
      const current = registeredNode(item.id);
      if (!current || current.host !== item.host || current.port !== item.port ||
          current.name !== item.name || current.version !== item.version ||
          (cancel ? engineWaitTicket(current) !== ticket : engineTarget(current) !== build || nodeEngineProfile(current) !== profile) ||
          (!cancel && profile === 'login' && (current.engine?.version !== item.engine?.version || current.engine_platform !== item.engine_platform)) ||
          (wait && current.engine_sync?.phase !== 'busy')) return toast(t('node_changed'),true);
      const body = cancel ? {cancel:ticket} : wait ? {wait:true} : {};
      if (!cancel && profile) body.profile = profile;
      await api(nodeRequestPath(item.id,'align-engine'),'POST',body);
      toast(t(cancel ? 'engineCancelled' : wait ? 'engineWaiting' : 'engineQueued'));
    });
    return;
  }
  const update = event.target.closest('[data-node-update]');
  if (update) {
    const node = nodeRouting?.nodes.find(item => item.id === update.dataset.nodeUpdate);
    const version = updateInfo?.latest;
    if (!node || !isNodeUpdateAvailable(node.version, version)) return;
    if (!await askAction({ title:'nodeUpdate', message:fill('nodeUpdateConfirm', { name:nodeTitle(node), version }), confirmLabel:'nodeUpdate' })) return;
    await updateNodes(update, async () => {
      if (!sameNodeUpdateTarget(node, registeredNode(node.id), version)) throw new Error(t('node_changed'));
      const job = await api(nodeRequestPath(node.id,'update'), 'POST', {version, node_revision:node.node_revision});
      toast(t(job.phase === 'running' ? 'nodeUpdateRunning' : 'nodeUpdateQueued'));
    });
    return;
  }
  const test = event.target.closest('[data-node-test]');
  if (test) {
    selectedDiagnosticTarget = test.dataset.nodeTest;
    clearDiagnostics();
    openSetting('settings-network');
    await loadDiagnosticTargets(selectedDiagnosticTarget);
    $('#diagnostic-target').scrollIntoView({ block:'center' });
    await testConnection();
    return;
  }
  const keyButton = event.target.closest('[data-node-key]');
  if (keyButton) {
    const id = keyButton.dataset.nodeKey;
    const node = nodeRouting?.nodes.find(item => item.id === id);
    if (!node || $('#node-key-dialog').open) return;
    setBusy(keyButton, true);
    try {
      const result = await api(`/api/nodes/${encodeURIComponent(id)}/key${node.can_recover_key ? '/recover' : ''}`, 'POST', {});
      $('#node-key').value = result.key;
      $('#node-key-dialog').showModal();
      if (node.can_recover_key) void loadNodes();
    } catch (error) { toast(error.message, true); }
    finally { setBusy(keyButton, false); }
    return;
  }
  const button = event.target.closest('[data-remove-node]');
  if (!button) return;
  return removeReviewedNode(item,button);
});
setInterval(pollNodeView, 3000);

$('#add-form').onsubmit = async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const submit = form.querySelector('[type="submit"]');
  if (submit.disabled) return;
  const copyMode = copyPreference.value;
  const formLanguage = language;
  const formData = new FormData(form);
  const username = formData.get('username').trim();
  const password = formData.get('password');
  const mode = $('#new-expiry-mode').value;
  const max_same_clients = Number(formData.get('max_same_clients'));
  setBusy(submit, true);
  try {
    const trialHours = {test1:1, test2:2}[mode];
    const expiry = trialHours ? {test_hours:trialHours} : expiryPayload(mode, formData.get('days'), formData.get('expiry_date'));
    const policy = newTunnelPolicy;
    const latest = cachedState?.tunnel_policy;
    if ((policy?.gateways?.length || latest?.gateways?.length) && policy?.revision !== latest?.revision) {
      throw new Error(t('tunnel_changed'));
    }
    const target = formData.get('server');
    const select = $('#new-tunnel');
    if (!select.disabled && !select.checkValidity()) throw new Error(select.validationMessage);
    if ((!select.disabled || managedTunnels(policy).length || policy?.default) && !target) throw new Error(t('tunnel_required'));
    const assignment = {};
    if (target) {
      const {multi, nodes, tunnels, allNodes, all} = newServerSelection();
      if (allNodes) assignment.node_all = true;
      else if (nodes.length) assignment.nodes = nodes;
      if (all) assignment.tunnel_all = true;
      else if (tunnels.length) {
        if (multi) assignment.tunnels = tunnels;
        else assignment.tunnel = tunnels[0];
      } else if (target === '*') assignment.tunnel = '';
      if (policy?.revision && (all || tunnels.length || target === '*')) assignment.tunnel_revision = policy.revision;
    }
    const result = await api('/api/users', 'POST', { username, password, ...expiry, max_same_clients, ...assignment });
    form.reset();
    syncCopyPreference();
    $('#new-expiry-mode').value = 'days';
    $('#add-form [name="days"]').value = '30';
    setExpiryInputs($('#new-expiry-mode'), $('#new-days-wrap'), $('#new-date-wrap'), $('#add-form [name="days"]'), $('#add-form [name="expiry_date"]'));
    $('#add-form-wrap').classList.add('hidden');
    $('#customer-search').value = '';
    $('#customer-filter').value = 'all';
    $('#tunnel-filter').value = '';
    customerTrafficFirst = false;
    customerPage = 1;
    await offerCustomerMessage({user:username, password, limit:max_same_clients, url:result.setup_url,
      panelLanguage:formLanguage}, copyMode);
    await load();
    const row = [...$('#users-body').querySelectorAll('.customer-detail')].find((item) => item.dataset.user === username);
    if (row) row.classList.add('row-new');
    toast(t('customerAdded'));
  } catch (error) {
    toast(error.message, true);
    if (error.code === 'tunnel_unavailable') await syncCustomers({force:true});
  }
  finally { setBusy(submit, false); }
};

function previewExpiry() {
  const {expiresAt, disabled} = expiryTarget;
  const mode = $('#expiry-mode').value;
  const now = Math.floor(Date.now()/1000 + serverOffset);
  const format = seconds => dateText(seconds, {dateStyle:'medium', timeStyle:'short'});
  const notes = [];
  let preview = '—';
  if (mode === 'extend') notes.push(t(expiresAt > now ? 'extendActiveHint' : 'extendExpiredHint'));
  if (mode === 'days' && expiresAt > now) notes.push(t('replaceDaysHint'));
  if (mode === 'unlimited' && !expiresAt) notes.push(t('unlimitedDaysHint'));
  if (disabled) notes.push(t('disabledExpiryHint'));
  if (mode === 'unlimited') preview = t('unlimitedDate');
  else if (mode === 'date') {
    if ($('#expiry-date').value) preview = format(toLocalExpiryTimestamp($('#expiry-date').value));
  } else {
    const days = $('#expiry-days').valueAsNumber;
    if (Number.isInteger(days) && days > 0 && days <= 3650) {
      const base = mode === 'extend' ? Math.max(now, expiresAt) : now;
      preview = format(base + days * 86400);
    }
  }
  $('#expiry-current').textContent = format(expiresAt);
  $('#expiry-preview').textContent = preview;
  $('#expiry-hint').textContent = notes.join(' ');
  $('#expiry-hint').hidden = !notes.length;
  $('#expiry-error').hidden = true;
}
function setExpiryMode() {
  setExpiryInputs($('#expiry-mode'), $('#expiry-days-wrap'), $('#expiry-date-wrap'), $('#expiry-days'), $('#expiry-date'));
  const quick = $('#expiry-quick');
  quick.hidden = $('#expiry-mode').value !== 'extend' || !expiryTarget?.expiresAt;
  if (!quick.hidden) {
    const base = Math.max(Math.floor(Date.now()/1000 + serverOffset), expiryTarget.expiresAt);
    for (const button of quick.querySelectorAll('button')) {
      const days = Number(button.dataset.extendDays);
      button.textContent = fill('customerQuickDays', {days});
      const date = document.createElement('small');
      date.textContent = dateText(base + days * 86400, {day:'numeric', month:'short', year:'2-digit'});
      button.append(date);
    }
  }
  previewExpiry();
}
$('#expiry-quick').onclick = event => {
  const button = event.target.closest('button[data-extend-days]');
  const form = $('#expiry-form');
  if (!button || $('#expiry-mode').value !== 'extend' || !expiryTarget?.expiresAt || form.querySelector('[type=submit]').disabled) return;
  $('#expiry-days').value = button.dataset.extendDays;
  previewExpiry();
  // The same server-side account + expiry checks and duplicate submit guard
  // apply whether the duration is a preset or entered manually.
  form.requestSubmit();
};
function openExpiryDialog(user, expiresAt, expectedProfile) {
  if ($('#expiry-dialog').open) return;
  const disabled = cachedState?.users?.find(item => item.username === user)?.status === 'disabled';
  expiryTarget = {user, expectedProfile, expiresAt, disabled};
  $('#expiry-title').textContent = fill('expiryTitle', { user });
  $('#expiry-mode option[value=extend]').disabled = !expiresAt;
  $('#expiry-mode').value = expiresAt ? 'extend' : 'unlimited';
  $('#expiry-days').value = '';
  if (expiresAt) {
    const d = new Date(expiresAt * 1000);
    const localDate = new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0,10);
    $('#expiry-date').value = localDate;
  } else $('#expiry-date').value = '';
  setExpiryMode();
  $('#expiry-dialog').showModal();
}
$('#expiry-mode').onchange = setExpiryMode;
$('#expiry-days').oninput = previewExpiry;
$('#expiry-date').oninput = previewExpiry;
$('#cancel-expiry').onclick = () => {
  if (!$('#expiry-form [type="submit"]').disabled) void closeModal($('#expiry-dialog'));
};
$('#expiry-form').onsubmit = async (event) => {
  event.preventDefault();
  const dialog = $('#expiry-dialog');
  const submit = $('#expiry-form [type="submit"]');
  if (submit.disabled || dialog.classList.contains('is-closing')) return;
  const feedback = $('#expiry-error');
  feedback.hidden = true;
  $('#cancel-expiry').disabled = true;
  setBusy(submit, true);
  try {
    const mode = $('#expiry-mode').value;
    const payload = expiryPayload(mode, $('#expiry-days').value, $('#expiry-date').value);
    const {user, expectedProfile, expiresAt} = expiryTarget;
    const change = mode === 'extend' ? {renew_from:expiresAt, add_days:payload.days} : {...payload, expected_expiry:expiresAt};
    const action = mode === 'extend' ? 'extend' : 'expiry';
    await api(`/api/users/${encodeURIComponent(user)}/${action}`, 'POST', {...change, expected_profile:expectedProfile});
    await closeModal(dialog);
    await load();
    toast(t('expiryUpdated'));
  } catch (error) {
    feedback.textContent = error.message;
    feedback.hidden = false;
  } finally {
    $('#cancel-expiry').disabled = false;
    setBusy(submit, false);
  }
};

// Display the local directory immediately. Only a verified read can unlock editing.
// Keep the original customer identity outside the DOM throughout the edit.
const customerAccess90 = new WeakMap();

function closeAccess90(menu) {
  const close = customerAccess90.get(menu);
  if (close) close();
}

function singleServer97(account) {
  return !account.general && !account.node_all && !account.tunnel_all &&
    (account.nodes || []).length + assignedIds(account).length === 1;
}

function selectedAccess90(account) {
  if (account.backup_order) return t('backupPair97');
  const count = (account.nodes || []).length + assignedIds(account).length;
  return count || account.node_all || account.tunnel_all ? fill('accessCount90',{count}) : '';
}

async function editCustomerAccess90(row, button) {
  const menu = button.closest('.customer-more-menu');
  if (customerAccess90.has(menu)) return closeAccess90(menu);
  const account = customerRows.get(row);
  const username = account.username, expected = account.profile_token, favorite = account.favorite_id;
  const policy = cachedState?.tunnel_policy, revision = policy?.revision;
  const anchor = row.querySelector('[data-menu-toggle]');
  const countLabel = button.querySelector('small');
  const box = document.createElement('section');
  box.className = 'customer-access';
  box.setAttribute('aria-label', t('accessTitle90'));
  box.textContent = t('loading');
  const controller = new AbortController();
  const {signal} = controller;
  const isCurrent = () => !signal.aborted && row.open && box.isConnected && !menu.hidden &&
    customerRows.get(row)?.profile_token === expected && cachedState?.tunnel_policy?.revision === revision;
  const position = () => { if (!menu.hidden && menu.isConnected) positionCustomerMenu(menu,anchor); };
  function close() {
    controller.abort();
    customerAccess90.delete(menu);
    box.remove();
    countLabel.textContent = selectedAccess90(account);
    button.setAttribute('aria-expanded','false');
    position();
  }
  customerAccess90.set(menu, close);
  button.after(box);
  button.setAttribute('aria-expanded','true');
  const unavailable = !expected || !validPin(favorite) || !revision ? 'deleteRefresh' :
    !policy.hook_ready ? 'tunnel_hook' : account.pending_move ? 'move_pending' : null;
  if (unavailable) {
    box.textContent = t(unavailable);
    box.setAttribute('role','alert');
    position();
    return;
  }
  const label = key => escapeHtml(t(key));
  box.innerHTML = `
    <div class="customer-access-tools">
      <input type="search" autocomplete="off" placeholder="${label('accessSearch90')}" aria-label="${label('accessSearch90')}">
      <select aria-label="${label('accessSort90')}"><option value="latest">${label('cardLatest')}</option><option value="name">${label('accessByName90')}</option></select>
    </div>
    <label class="customer-access-general" hidden><input type="checkbox" data-access-backup>
      <span>${label('singleServer97')} · <strong>${label('backupAdd97')}</strong></span>
    </label>
    <div class="customer-access-all">
      <label><input type="checkbox" name="node_all">${label('accessNodes90')}</label>
      <label><input type="checkbox" name="tunnel_all">${label('tunnelAll')}</label>
    </div>
    <small class="customer-access-hint"></small>
    <div class="customer-access-list"></div>
    <label class="customer-access-general"><input type="checkbox" name="general">${label('generalRouteHeading')}</label>
    <small role="alert"></small>
    <div class="customer-access-footer">
      <button type="button" class="button ghost" data-access-cancel>${label('cancel')}</button>
      <button type="button" class="button primary" data-access-save>${label('save')}</button>
    </div>`;
  const search = box.querySelector('input[type=search]');
  const sort = box.querySelector('select');
  const list = box.querySelector('.customer-access-list');
  const submit = box.querySelector('[data-access-save]');
  const backup = box.querySelector('[data-access-backup]');
  const error = box.querySelector('[role=alert]');
  const hint = box.querySelector('.customer-access-hint');
  const general = box.querySelector('[name=general]');
  const all = {node:box.querySelector('[name=node_all]'), tunnel:box.querySelector('[name=tunnel_all]')};
  let view, customer, local, selected, entries;
  function showDirectory(nodes) {
    box.setAttribute('aria-busy',String(!view));
    general.disabled = !view;
    all.node.checked = customer.node_all;
    all.tunnel.checked = customer.tunnel_all;
    general.checked = customer.general;
    local = customer.nodes.includes('local');
    selected = {
      node:new Set(customer.node_all ? [] : customer.nodes.filter(id => id !== 'local')),
      tunnel:new Set(customer.tunnel_all ? [] : customer.tunnels)
    };
    const servers = [
      ...nodes.filter(node => node.id !== 'local').map(node => ({
        ...node, kind:'node', title:node.name || node.host, domain:node.host, eligible:node.eligible ?? node.ready
      })),
      ...policy.gateways.map(gate => ({
        ...gate, kind:'tunnel', title:gate.alias || gate.domain, ready:gate.managed && gate.ready
      }))
    ];
    all.node.disabled = !view || (!customer.node_all && !servers.some(item => item.kind === 'node' && item.ready));
    all.tunnel.disabled = !view || (!customer.tunnel_all && !policy.gateways.some(gate => gate.eligible && gate.ready));
    backup.parentElement.hidden = !view || local || !singleServer97(customer);
    entries = servers.map(makeEntry);
    const top = list.scrollTop;
    update(false);
    filter();
    list.scrollTop = top;
  }
  function makeEntry(server) {
    const {id,kind,title,domain,ready} = server;
    const element = document.createElement('label');
    const badge = kind === 'node' ? 'newNodeType88' : 'newTunnelType88';
    const extra = [domain !== title && domain, ready === false && t(server.managed === false ? 'tunnelNotManaged' : 'unavailable')].filter(Boolean).join(' · ');
    element.innerHTML = `<input type="checkbox" data-kind="${kind}">
      <span><strong>${escapeHtml(title)}</strong>${extra ? '<small>' + escapeHtml(extra) + '</small>' : ''}</span>
      <b class="access-type-${kind}">${label(badge)}</b>`;
    const input = element.querySelector('input');
    input.value = id;
    input.onchange = () => {
      if (input.checked) selected[kind].add(id);
      else selected[kind].delete(id);
      update();
    };
    return {server,element,input,query:foldServer90([title,domain,t(badge)].join(' '))};
  }
  function filter() {
    const query = foldServer90(search.value.trim());
    const visible = entries.filter(entry => entry.query.includes(query));
    visible.sort(({server:a},{server:b}) => sort.value === 'latest' ? byNewestServer90(a,b) :
      a.title.localeCompare(b.title,locale(),{numeric:true}));
    list.replaceChildren(...visible.map(entry => entry.element));
    if (!visible.length && view) list.textContent = t('accessNone90');
    list.scrollTop = 0;
    position();
  }
  function update(reposition = true) {
    error.textContent = '';
    const isPrimary = server => customer[server.kind === 'node' ? 'nodes' : 'tunnels'].includes(server.id);
    const sole = selected.node.size + selected.tunnel.size + Number(local) === 1 &&
      !all.node.checked && !all.tunnel.checked && !general.checked &&
      (local || entries.some(({server}) => isPrimary(server) && selected[server.kind].has(server.id)));
    backup.disabled = !backup.checked && !sole;
    box.querySelector('.customer-access-all').hidden = backup.checked;
    const explicit = selected.node.size || selected.tunnel.size || all.node.checked || all.tunnel.checked;
    general.parentElement.hidden = Boolean(explicit);
    if (explicit) general.checked = false;
    let count = 0;
    for (const {server,input} of entries) {
      const covered = all[server.kind].checked;
      input.checked = covered ? server.eligible : selected[server.kind].has(server.id);
      input.disabled = !view || covered || (!server.ready && !input.checked) ||
        (backup.checked && (isPrimary(server) || (!input.checked && (!sole || !server.backup_ready))));
      if (input.checked) ++count;
    }
    const keepLocal = local && !all.node.checked && !general.checked;
    hint.textContent = [!view && t('loading'), all.node.checked && t('newNodesAll88'), all.tunnel.checked && t('accessAllHint'),
      keepLocal && t('accessLocal90')].filter(Boolean).join(' ');
    if (backup.checked) {
      const ready = entries.some(({server}) => !isPrimary(server) && server.ready && server.backup_ready);
      hint.textContent = t(ready ? 'backupPick97' : 'backupNone97');
    } else if (view && customer.backup_order?.length === 2) {
      const choices = {node:customer.nodes.slice(),tunnel:customer.tunnels.slice()};
      const pair = customer.backup_order.map(kind => {
        const id = choices[kind].shift();
        const item = entries.find(({server}) => server.id === id && server.kind === kind);
        if (!item || !item.input.checked || all[kind].checked) return '';
        return kind === 'node' ? nodeTitle(item.server) : gatewayLabel(item.server);
      });
      if (pair.every(Boolean)) hint.textContent = fill('backupReview97',{primary:pair[0],backup:pair[1]}).replace('\n',' / ');
    }
    if (view) countLabel.textContent = general.checked ? '' : fill('accessCount90',{count:count + Number(keepLocal)});
    // Removing the final selection must never silently open general access.
    submit.textContent = t(backup.checked ? 'backupAdd97' : 'save');
    submit.disabled = !view || (!explicit && !general.checked) ||
      (backup.checked && count + Number(keepLocal) !== 2);
    if (reposition) position();
  }
  search.oninput = sort.onchange = filter;
  backup.onchange = all.node.onchange = all.tunnel.onchange = general.onchange = update;
  box.querySelector('[data-access-cancel]').onclick = () => {
    close();
    button.focus({preventScroll:true});
  };
  submit.onclick = async () => {
    if (!view || submit.disabled) return;
    if (!isCurrent()) {
      error.textContent = t('node_changed');
      return;
    }
    const nodes = all.node.checked || general.checked ? [] : [...selected.node];
    if (local && !all.node.checked && !general.checked) {
      // Preserve the main server's prior position relative to surviving grants.
      const index = customer.nodes.indexOf('local');
      const next = customer.nodes.slice(index+1).find(id => nodes.includes(id));
      nodes.splice(next ? nodes.indexOf(next) : index, 0, 'local');
    }
    const payload = {mode:backup.checked ? 'backup' : 'access', members:[{username, expected_profile:expected}],
      revision, node_revision:view.revision, node_all:all.node.checked,
      tunnel_all:all.tunnel.checked, general:general.checked, nodes,
      tunnels:all.tunnel.checked || general.checked ? [] : [...selected.tunnel]};
    setBusy(submit,true);
    box.inert = true;
    error.textContent = '';
    try {
      const result = await reviewServerMove(payload,view,policy,signal,isCurrent);
      if (!result) return;
      if (box.isConnected) {
        hideCustomerMenu(menu);
        anchor.focus({preventScroll:true});
      }
      toast(result.queued ? fill('moveQueued87',{count:result.queued}) :
        t(payload.mode === 'backup' ? 'backupSaved97' : result.expanded ? 'accessAdded91' : 'accessSaved90'));
      if (customerSyncRequest) await customerSyncRequest;
      await syncCustomers({force:true, reportError:true});
      if (nodesVisible()) void reloadAfterNodeWrite();
    } catch (failure) {
      if (!signal.aborted) error.textContent = failure.message;
    } finally {
      if (box.isConnected) {
        box.inert = false;
        setBusy(submit,false);
        position();
      }
    }
  };
  // Search and sorting stay usable while the server checks the original
  // account. Never let a delayed response overwrite a draft or reopen a row.
  customer = {...account, nodes:account.nodes || [], tunnels:assignedIds(account)};
  showDirectory(cachedState.node_directory || []);
  if (compactCustomers.matches) box.scrollIntoView({block:'nearest'});
  else menu.scrollTop = Math.max(0, button.offsetTop - 8);
  try {
    const snapshot = await api('/api/nodes/access','GET',undefined,{signal,customerRef:favorite});
    if (signal.aborted) return;
    const fresh = snapshot.customers?.find(item => item.username === username);
    if (!isCurrent() || !snapshot.revision || !Array.isArray(snapshot.nodes) || fresh?.favorite_id !== favorite ||
        !Array.isArray(fresh.nodes) || !Array.isArray(fresh.tunnels)) throw new Error(t('node_changed'));
    if (fresh.pending_move) throw new Error(t('move_pending'));
    customer = fresh;
    view = {revision:snapshot.revision, nodes:snapshot.nodes};
    showDirectory(view.nodes);
  } catch (failure) {
    if (!signal.aborted) {
      box.removeAttribute('aria-busy');
      box.textContent = failure.message;
      box.setAttribute('role','alert');
      position();
    }
  }
}

function hideCustomerMenu(menu) {
  menu.hidden = true;
  closeAccess90(menu);
  menu.parentElement.querySelector('[data-menu-toggle]')?.setAttribute('aria-expanded','false');
}

function customerMenuGeometry(card, anchor, viewport, menuHeight, maxWidth) {
  const pad = 8;
  const minLeft = Math.max(card.left+pad, viewport.left+pad);
  const maxRight = Math.min(card.right-pad, viewport.right-pad);
  const width = Math.max(0, Math.min(maxWidth,maxRight-minLeft));
  const right = Math.max(minLeft+width,Math.min(anchor.right,maxRight));
  const left = right-width;
  const above = Math.max(0,anchor.top-viewport.top-pad);
  const below = Math.max(0,viewport.bottom-anchor.bottom-pad);
  const opensAbove = above >= menuHeight+pad || above >= below;
  const height = Math.max(0,Math.min(menuHeight,(opensAbove?above:below)-pad,viewport.height-2*pad));
  return {width,left:left-card.left,top:(opensAbove?anchor.top-pad-height:anchor.bottom+pad)-card.top,height,side:opensAbove?'above':'below'};
}
function positionCustomerMenu(menu, anchor) {
  if (compactCustomers.matches) return;
  const maxWidth = menu.querySelector('.customer-access') ? 400 : 284;
  const card = anchor.closest('.customer-expanded').getBoundingClientRect();
  const button = anchor.getBoundingClientRect();
  const visual = window.visualViewport;
  const left = visual?.offsetLeft || 0, top = visual?.offsetTop || 0;
  const width = visual?.width || document.documentElement.clientWidth;
  const height = visual?.height || window.innerHeight;
  const sticky = $('#customer-sticky').getBoundingClientRect();
  const topLimit = menu.querySelector('.customer-access') ? top : Math.max(top,Math.min(top+height,sticky.bottom));
  const viewport = {left,top:topLimit,width,height:Math.max(0,top+height-topLimit),right:left+width,bottom:top+height};
  menu.style.maxHeight = 'none';
  menu.style.width = customerMenuGeometry(card,button,viewport,0,maxWidth).width+'px';
  const geometry = customerMenuGeometry(card,button,viewport,menu.scrollHeight+2,maxWidth);
  menu.dataset.side = geometry.side;
  menu.style.left = geometry.left+'px';
  menu.style.right = 'auto';
  menu.style.bottom = 'auto';
  menu.style.top = geometry.top+'px';
  menu.style.maxHeight = geometry.height+'px';
}
$('#users-body').onclick = async (event) => {
  const menuToggle = event.target.closest('button[data-menu-toggle]');
  if (menuToggle) {
    const menu = $('#users-body').querySelector(`[data-menu-for="${CSS.escape(menuToggle.dataset.menuToggle)}"]`);
    const open = menuToggle.getAttribute('aria-expanded') !== 'true';
    $('#users-body').querySelectorAll('.customer-more-menu:not([hidden])').forEach(hideCustomerMenu);
    if (menu) {
      menu.hidden = !open;
      menuToggle.setAttribute('aria-expanded', String(open));
      if (open) {
        // A delayed scroll event may arrive after the opening click.
        menu.dataset.openY = String(window.scrollY);
        positionCustomerMenu(menu, menuToggle);
      }
    }
    return;
  }
  const button = event.target.closest('button[data-action]');
  if (!button) return;
  const row = button.closest('.customer-detail');
  const openMenuButton = row?.querySelector('[data-menu-toggle]');
  const menu = row?.querySelector('.customer-more-menu');
  const user = button.dataset.user;
  const action = button.dataset.action;
  if (action === 'server-access') return editCustomerAccess90(row,button);
  if (menu && action !== 'account-switch') hideCustomerMenu(menu);
  const path = `/api/users/${encodeURIComponent(user)}`;
  if (action === 'inspect' || action === 'close-info') {
    if (!row.open || !compactCustomers.matches) return;
    if (action === 'close-info' || row.hasAttribute('data-inspecting')) {
      closeCustomerInformation(row);
      openMenuButton.focus();
    } else {
      const account = customerRows.get(row);
      row.setAttribute('data-inspecting','');
      button.setAttribute('aria-expanded','true');
      row.querySelector('.customer-expanded').insertAdjacentHTML('beforeend',customerInformation(account));
      paintCustomerRow(row, account, customerFormats().decimal);
      row.querySelector('[data-action="close-info"]').focus();
    }
    return;
  }
  if (action === 'copy-setup') {
    try {
      await copyText(button.dataset.url);
      toast(t('personalSetupCopied'));
    } catch {
      await askAction({ title:'personalSetup', message:t('clipboardUnavailable'), confirmLabel:'closeModal', copy:button.dataset.url });
    }
    return;
  }
  if (action === 'qr') { openProfileQr(user, button.dataset.url); return; }
  if (action === 'clients') {
    if (user !== 'Userrtm') return openClientHistory(user);
    const original = customerRows.get(row);
    if (!original || original.username !== user || !currentHistoryAccount(original)) return toast(t('deleteRefresh'), true);
    return openClientHistory(user);
  }
  if (action === 'disconnects') { void toggleDisconnects(row, button); return; }
  // Capture before the first dialog or await. A refresh can replace a
  // customer with a different account using the same username.
  const expectedProfile = cachedState?.users?.find(item => item.username === user)?.profile_token;
  if (typeof expectedProfile !== 'string' || !expectedProfile) return toast(t('deleteRefresh'), true);
  if (action === 'server-move' || action === 'cancel-move') {
    const account = customerRows.get(row);
    if (account?.profile_token !== expectedProfile) return toast(t('deleteRefresh'), true);
    if (action === 'server-move') return openTunnelAccess(undefined, undefined, undefined, {customer:account});
    const move = account.pending_move;
    if (!move?.id) return toast(t('move_changed'),true);
    if (!await askAction({title:'moveCancel87',message:user + ' → ' + pendingDestination(move)})) return;
    try {
      await api('/api/server-access/cancel','POST',{username:user,expected_profile:expectedProfile,move_id:move.id});
      toast(t('moveCancelled87'));
    } catch (error) {
      toast(error.message,true);
    }
    if (customerSyncRequest) await customerSyncRequest;
    await syncCustomers({force:true});
    return;
  }
  if (action === 'favorite') {
    const account = customerRows.get(row);
    if (account?.profile_token !== expectedProfile) return toast(t('deleteRefresh'), true);
    return toggleCustomerStar(account);
  }
  if (action === 'device-login') {
    const original = customerRows.get(row);
    if (user === 'Userrtm' || original?.username !== user || original?.profile_token !== expectedProfile) return toast(t('deleteRefresh'), true);
    return openDeviceLogin98(original);
  }
  if (action === 'note') {
    const original = customerRows.get(row);
    if (original?.profile_token !== expectedProfile) return toast(t('deleteRefresh'), true);
    return openCustomerNote(original);
  }
  if (action === 'renew-month') {
    if (button.disabled) return;
    button.disabled = true;
    try {
      await api(`${path}/expiry`, 'POST', {renew_from:Number(button.dataset.expires), expected_profile:expectedProfile});
      toast(t('expiryUpdated'));
    } catch (error) { toast(error.message, true); }
    finally { button.disabled = false; }
    await load();
    return;
  }
  if (action === 'expiry') { openExpiryDialog(user, Number(button.dataset.expires) || null, expectedProfile); return; }
  if (credentialReceipt?.user === user && ['limit','account-switch','password','delete'].includes(action)) {
    clearCredentialReceipt();
  }
  if (action === 'account-switch') {
    if (button.disabled) return;
    if (button.dataset.status === 'expired') {
      if (menu) hideCustomerMenu(menu);
      openExpiryDialog(user, Number(button.dataset.expires) || null, expectedProfile);
      return;
    }
    const active = button.dataset.status !== 'active';
    button.disabled = true;
    button.setAttribute('aria-busy','true');
    try {
      const result = await api(`${path}/status`, 'POST', {active, expected_profile:expectedProfile});
      // Change the switch only after the backend confirms the mutation.
      button.setAttribute('aria-checked',String(active));
      button.dataset.status = active ? 'active' : 'disabled';
      button.querySelector('small').textContent = t(active?'active':'accountPaused');
      const current = cachedState?.users?.find(item=>item.username===user && item.profile_token===expectedProfile);
      if (current) {
        current.status = active ? 'active' : 'disabled';
        customerSummaries.delete(cachedState.users);
        customerTags81.delete(cachedState);
        armExpiryTimer();
        renderUsers(cachedState.users);
      }
      toast(t(result.sessions_pending ? 'closingPending' : active ? 'enabledToast' : 'disabledToast'), Boolean(result.sessions_pending));
      await load();
    } catch (error) { toast(error.message,true); }
    finally { button.disabled=false; button.removeAttribute('aria-busy'); }
    return;
  }
  try {
    if (action === 'limit') {
      const value = await askAction({ title:'deviceLimitAction', message:user + ' · ' + t('daysPrompt'),
        field:{ type:'number', value:button.dataset.limit || '1' } });
      if (value === null) return;
      const limit = Number(value);
      if (!Number.isInteger(limit) || limit < 1 || limit > 10) throw new Error(t('limitInvalid'));
      const before = Number(button.dataset.limit) || 1;
      const change = {max_same_clients:limit, expected_limit:before, expected_profile:expectedProfile};
      if (limit < before) return openLimitReview(user, path, change);
      await api(`${path}/limit`, 'POST', change);
      toast(t('limitUpdated'));
    } else if (action === 'delete') {
      const selected = customerRows.get(row);
      if (selected?.username !== user || selected.profile_token !== expectedProfile) return toast(t('deleteRefresh'), true);
      const message = `${fill('confirmDelete', { user })} ${t('deleteConsequences')} ${t('bin81Notice')}`;
      if (!await askAction({ title:'deleteAccount', message, confirmLabel:'delete', danger:true })) return;
      const result = await api(path, 'DELETE', { expected_profile:expectedProfile });
      toast(t(result.sessions_pending ? 'closingPending' : 'customerDeleted'), Boolean(result.sessions_pending));
    } else if (action === 'password') {
      const password = await askAction({ title:'editVpnPassword', message:fill('passwordPrompt', { user }), field:{ type:'password' } });
      if (password === null) return;
      if (!password || password.length > 128) throw new Error(t('passwordInvalid'));
      await api(`${path}/password`, 'POST', { password, expected_profile:expectedProfile });
      toast(t('passwordSetupUpdated'));
    }
    await load();
  } catch (error) { toast(error.message, true); }
};

document.addEventListener('click', event => {
  if (event.composedPath().some(node => node.matches?.('.customer-more-wrap, #action-dialog'))) return;
  $('#users-body')?.querySelectorAll('.customer-more-menu:not([hidden])').forEach(hideCustomerMenu);
});

document.addEventListener('keydown', event => {
  if (event.key !== 'Escape' || $('#action-dialog').open) return;
  const menu = $('#users-body')?.querySelector('.customer-more-menu:not([hidden])');
  if (!menu) return;
  if (customerAccess90.has(menu)) {
    closeAccess90(menu);
    menu.querySelector('[data-action=server-access]').focus();
    return;
  }
  hideCustomerMenu(menu);
  menu.parentElement.querySelector('[data-menu-toggle]')?.focus();
});
window.addEventListener('resize', () => {
  $('#users-body')?.querySelectorAll('.customer-more-menu:not([hidden])').forEach(menu => {
    if (customerAccess90.has(menu)) positionCustomerMenu(menu,menu.parentElement.querySelector('[data-menu-toggle]'));
    else hideCustomerMenu(menu);
  });
});
window.addEventListener('scroll', (event) => {
  if (compactCustomers.matches || (event.target instanceof Element && event.target.closest('.customer-more-menu, #action-dialog'))) return;
  const menu = $('#users-body')?.querySelector('.customer-more-menu:not([hidden])');
  if (!menu || $('#action-dialog').open || (event.target === document && Number(menu.dataset.openY) === window.scrollY)) return;
  // Focusing a control or folding the access editor can scroll the document
  // after the click. Keep the menu attached while its customer is in view.
  if (event.target === document && (customerAccess90.has(menu) || menu.contains(document.activeElement))) {
    const anchor = menu.parentElement.querySelector('[data-menu-toggle]');
    const rect = anchor.getBoundingClientRect();
    if (rect.bottom > Math.max(0,$('#customer-sticky').getBoundingClientRect().bottom) && rect.top < window.innerHeight) {
      menu.dataset.openY = String(window.scrollY);
      positionCustomerMenu(menu,anchor);
      return;
    }
  }
  hideCustomerMenu(menu);
}, true);

$('#save-dns').onclick = async (event) => {
  const button = event.currentTarget;
  setBusy(button, true);
  const dns = $('#dns-input').value.split(/\s+/).filter(Boolean);
  try {
    const saved = await api('/api/dns', 'POST', { dns });
    toast(t(saved.changed === false ? 'dnsUnchanged' : 'dnsSaved'));
    await load();
    if (diagnosticsReport) await testConnection();
  }
  catch (error) { toast(error.message, true); }
  finally { setBusy(button, false); }
};

// v1.8.40–41 updaters check this file for the retired /api/youtube endpoint.
$('#adguard-preset').onclick = () => {
  $('#dns-input').value = '94.140.14.14\n94.140.15.15';
  $('#dns-test-result').hidden = true;
  $('#dns-input').focus();
};
$('#dns-presets').onclick = () => {
  const values = new Set($('#dns-input').value.split(/\s+/).filter(Boolean));
  for (const address of ['8.8.4.4', '9.9.9.9']) values.add(address);
  $('#dns-input').value = [...values].slice(0, 4).join('\n');
};
$('#dns-test').onclick = async (event) => {
  const button = event.currentTarget;
  setBusy(button, true);
  try {
    const dns = [...new Set($('#dns-input').value.split(/\s+/).filter(Boolean))];
    const result = await api('/api/dns/test', 'POST', { dns });
    $('#dns-test-result').hidden = false;
    $('#dns-test-result').textContent = result.results.map(item => `${item.address}: ${item.ok ? t('dnsResponds') : t('dnsNoResponse')}`).join(' · ');
  } catch (error) { toast(error.message, true); }
  finally { setBusy(button, false); }
};
function parseDnsRules() {
  const rules = JSON.parse($('#dns-routing-rules').value || '[]');
  if (!Array.isArray(rules)) throw new Error(t('dnsRulesInvalid'));
  return rules;
}
function dnsRoutingDefaults() {
  return [...new Set($('#dns-routing-defaults').value.split(/\s+/).filter(Boolean))];
}
$('#save-smart-dns').onclick = async (event) => {
  const button = event.currentTarget;
  setBusy(button, true);
  try {
    const result = await api('/api/dns/routing', 'POST', { enabled: true, default_upstreams: dnsRoutingDefaults(), rules: parseDnsRules() });
    toast(t('smartDnsSaved'));
    $('#smart-dns-status').textContent = `${t('smartDnsEnabled')} · ${result.client_dns}`;
    await load();
  } catch (error) { toast(error.message === 'Unexpected server response.' ? t('dnsRulesInvalid') : error.message, true); }
  finally { setBusy(button, false); }
};
$('#disable-smart-dns').onclick = async (event) => {
  const button = event.currentTarget;
  setBusy(button, true);
  try {
    await api('/api/dns/routing', 'POST', { enabled: false, default_upstreams: dnsRoutingDefaults().length ? dnsRoutingDefaults() : ['1.1.1.1'], rules: [] });
    toast(t('smartDnsDisabled'));
    await load();
  } catch (error) { toast(error.message, true); }
  finally { setBusy(button, false); }
};
const backupFields = ['#telegram-token', '#backup-passphrase', '#backup-confirm'];
const backupButtons = ['#save-backup-settings', '#send-backup-now', '#restore-backup'];
let backupBusy = false;
let backupSummary = null;
let backupRevision = 0;
const backupErrors = new Map([
  ['encryption_required', 'backupPaused'], ['worker_start_failed', 'backupWorkerFailed'],
  ['delivery_failed', 'backupDeliveryFailed']
]);

function markBackupDestination() {
  const saved = cachedState?.settings?.telegram_backup?.chat_id ?? '';
  $('#backup-destination-change').hidden = !backupSummary?.otherChat && !$('#telegram-token').value &&
    $('#telegram-chat-id').value.trim() === saved;
}
$('#telegram-token').addEventListener('input',markBackupDestination);
$('#telegram-chat-id').addEventListener('input',markBackupDestination);

function readBackupSummary(backup) {
  // Keep only timestamps and display keys. Never show raw worker messages.
  const info = backup.summary || {};
  const time = value => Number.isSafeInteger(value) && value > 0 && value <= 253402300799 ? value : null;
  const kind = value => value === 'manual' ? 'backupManualKind' : value === 'automatic' ? 'backupAutoKind' : '';
  return {
    success:time(info.last_success_at), successKind:kind(info.last_success_kind),
    failure:time(info.last_failure_at), failureKind:kind(info.last_failure_kind),
    noSuccess:info.last_success_at === null,
    noFailure:info.last_failure_at === null && !info.error_code,
    error:backupErrors.get(info.error_code) || 'backupFailed',
    due:time(info.next_run_at), configured:backup.configured, ready:backup.encryption_ready,
    interval:String(backup.interval_hours),
    otherChat:backup.chat_id != null && backup.chat_id !== cachedState?.settings?.telegram_backup?.chat_id
  };
}
function renderBackupSummary(backup) {
  if (backup) {
    backupSummary = readBackupSummary(backup);
    backupRevision++;
    $('#backup-summary-error').hidden = true;
  }
  const info = backupSummary;
  if (!info) return;
  markBackupDestination();
  const date = epoch => dateText(epoch, {dateStyle:'medium', timeStyle:'short'});
  const row = (selector, value, note = '', tone = '') => {
    const el = $(selector);
    el.dataset.tone = tone;
    for (const [field, text] of [['.backup-value',value],['small',note]]) {
      const target = el.querySelector(field);
      if (target.textContent !== text) target.textContent = text;
    }
  };
  const last = info.success ? date(info.success) : t(info.noSuccess ? 'backupNoneSent' : 'unknown');
  $('#overview-backup').textContent = last;
  const auto = ['5','10','24'].includes(info.interval);
  settingStatus('telegram-backups', !info.configured ? t('backupNotConfigured') : !auto ? t('backupOff')
    : !info.ready ? t('backupPaused') : t('backup'+info.interval+'h'));
  if (info.success) row('#backup-last-success', date(info.success), info.successKind && t(info.successKind), 'success');
  else row('#backup-last-success', t(info.noSuccess ? 'backupNoneSent' : 'unknown'));
  if (info.configured === false) row('#backup-next-run', t('backupNotConfigured'));
  else if (info.interval === 'off') row('#backup-next-run', t('backupOff'));
  else if (info.ready === false) row('#backup-next-run', t('backupPaused'));
  else if (info.due) {
    const delay = Date.now()/1000 + serverOffset - info.due;
    const note = delay < 0 ? '' : t(delay < 3600 ? 'backupDue' : 'backupOverdue');
    row('#backup-next-run', date(info.due), note, delay >= 3600 ? 'late' : 'scheduled');
  } else row('#backup-next-run', t('unknown'));
  if (info.failure) {
    const note = [info.failureKind && t(info.failureKind), t(info.error)].filter(Boolean).join(' · ');
    row('#backup-last-failure', date(info.failure), note, info.failure >= (info.success || 0) ? 'failure' : '');
  } else row('#backup-last-failure', t(info.noFailure ? 'backupNoFailure' : 'unknown'));
}
async function refreshBackupSummary() {
  const button = $('#backup-summary-refresh');
  if (document.hidden || !(document.body.dataset.view === 'overview' ||
      (document.body.dataset.view === 'settings' && $('#telegram-backups').open)) || button.disabled || backupBusy || !cachedState) return;
  const revision = backupRevision;
  setBusy(button, true);
  try {
    const {telegram_backup: backup} = await api('/api/maintenance');
    if (!backup?.summary) throw new Error();
    if (revision === backupRevision) renderBackupSummary(backup);
  } catch {
    if (revision === backupRevision) $('#backup-summary-error').hidden = false;
  } finally { setBusy(button, false); }
}
$('#backup-summary-refresh').onclick = refreshBackupSummary;
$('#telegram-backups').addEventListener('toggle', refreshBackupSummary);
document.addEventListener('visibilitychange', refreshBackupSummary);
setInterval(refreshBackupSummary, 60000);

function clearBackupSecrets() {
  for (const id of [...backupFields, '#restore-passphrase']) $(id).value = '';
  markBackupDestination();
  clearMigration();
}
window.addEventListener('pagehide', clearBackupSecrets);
function backupReady() {
  const settings = cachedState?.settings?.telegram_backup;
  return Boolean(settings?.configured && settings.encryption_ready);
}
function setBackupBusy(button, busy) {
  backupBusy = busy;
  $('#migration-controls').disabled = busy;
  if (busy) backupRevision++; // Ignore a background request started before a change.
  setBusy(button, busy);
  for (const id of backupButtons) $(id).disabled = busy;
  $('#send-backup-now').disabled = busy || !backupReady();
}
function renderBackupSettings(backup, refresh) {
  if (refresh) {
    $('#telegram-chat-id').value = backup.chat_id || '';
    $('#backup-interval').value = backup.interval_hours || 'off';
  }
  renderBackupSummary(refresh ? backup : null);
  $('#backup-migration').hidden = !backup.configured || backupReady() || !['5','10','24'].includes(String(backup.interval_hours));
  $('#backup-key-status').textContent = t(backupReady() ? 'backupKeyReady' : 'backupKeyNeeded');
  $('#backup-key-status').classList.toggle('warning', !backupReady());
  $('#send-backup-now').disabled = backupBusy || !backupReady();
  if (!backupBusy) $('#backup-status').textContent = backup.configured ? t('backupConfigured') : t('backupNotConfigured');
}
function validBackupPassphrase(value) {
  // Match Python str.isprintable(), which permits ordinary ASCII spaces.
  const length = Array.from(value).length;
  return length >= 8 && length <= 256 && value.trim() === value && !/[\p{C}\p{Z}]/u.test(value.replaceAll(' ', ''));
}
$('#storage-key').onclick = $('#open-backup-settings').onclick = () => {
  openSetting('telegram-backups');
  $('#backup-passphrase').focus();
};
$('#save-backup-settings').onclick = async (event) => {
  if (backupBusy) return;
  const button = event.currentTarget;
  const passphrase = $('#backup-passphrase').value;
  const interval = $('#backup-interval').value;
  if (passphrase !== $('#backup-confirm').value) return toast(t('backupKeyMismatch'), true);
  if (passphrase && !validBackupPassphrase(passphrase)) return toast(t('backupKeyInvalid'), true);
  if (!passphrase && !backupReady() && interval !== 'off') return toast(t('backupKeyNeeded'), true);
  if (passphrase) {
    const warnings = [];
    if (Array.from(passphrase).length < 16) warnings.push(t('backupKeyShort'));
    if (backupReady()) warnings.push(t('backupKeyRotate'));
    if (warnings.length && !await askAction({title:'saveBackupSettings', message:warnings.join('\n\n')})) return;
    if (backupBusy || passphrase !== $('#backup-passphrase').value || passphrase !== $('#backup-confirm').value) return;
  }
  const token = $('#telegram-token').value;
  const chat_id = $('#telegram-chat-id').value.trim() || cachedState.settings.telegram_backup?.chat_id || '';
  clearBackupSecrets();
  setBackupBusy(button, true);
  try {
    const saved = await api('/api/backups/configure', 'POST', { token, chat_id, interval, passphrase });
    if (!saved.configured) throw new Error();
    // Never cache the plaintext fields or copy arbitrary worker output into state.
    const settings = { configured:true, chat_id, interval_hours:interval, encryption_ready:saved.encryption_ready === true };
    cachedState.settings.telegram_backup = settings;
    renderBackupSettings({...settings, summary:saved.summary}, true);
    if (storage && Number($('#storage-keep').value) === storage.keep) void loadStorage();
    if (reportVisible()) void loadHealth();
    $('#backup-status').textContent = t('backupSettingsSaved');
    toast(t('backupSettingsSaved'));
  } catch { toast(t('backupSaveFailed'), true); }
  finally { setBackupBusy(button, false); }
};
$('#send-backup-now').onclick = async (event) => {
  if (backupBusy || !backupReady()) return;
  if (backupSummary?.otherChat) return toast(t('backupRefreshFailed'),true);
  const saved = cachedState.settings.telegram_backup;
  if (backupFields.some(id => $(id).value) || $('#telegram-chat-id').value.trim() !== (saved.chat_id || '')
      || $('#backup-interval').value !== String(saved.interval_hours || 'off')) return toast(t('backupSaveFirst'), true);
  const button = event.currentTarget;
  setBackupBusy(button, true);
  try {
    const result = await api('/api/backups/send', 'POST', {});
    if (!result.started || !result.backup_id) throw new Error();
    $('#backup-status').textContent = t('backupSending');
    toast(t('backupStarted'));
    return await pollBackupJob('backup', result.backup_id);
  } catch { toast(t('backupFailed'), true); }
  finally { setBackupBusy(button, false); }
  void refreshBackupSummary(); // A worker startup failure may have been recorded.
};
$('#restore-backup-file').onchange = event => {
  const name = event.target.files?.[0]?.name || '';
  $('#restore-passphrase').value = '';
  $('#restore-key-fields').hidden = !/\.ugbackup$/i.test(name);
  $('#restore-legacy-hint').hidden = !/\.zip$/i.test(name);
};
$('#restore-backup').onclick = async (event) => {
  if (backupBusy) return;
  const file = $('#restore-backup-file').files?.[0];
  if (!file || !/\.(ugbackup|zip)$/i.test(file.name)) return toast(t('chooseBackup'), true);
  const encrypted = /\.ugbackup$/i.test(file.name);
  const passphrase = encrypted ? $('#restore-passphrase').value : '';
  if (encrypted && (passphrase || !cachedState?.settings?.telegram_backup?.encryption_ready)
      && !validBackupPassphrase(passphrase)) return toast(t('backupKeyInvalid'), true);
  const button = event.currentTarget;
  if (!await askAction({title:'restoreBackupButton', message:t('confirmBackupRestore'), danger:true})
      || backupBusy || file !== $('#restore-backup-file').files?.[0]
      || encrypted && passphrase !== $('#restore-passphrase').value) return;
  clearBackupSecrets();
  setBackupBusy(button, true);
  try {
    const form = new FormData();
    form.append('backup', file, file.name);
    if (passphrase) form.append('passphrase', passphrase);
    const response = await fetch('/api/backups/restore', { method:'POST', cache:'no-store', headers:{ 'X-CSRF-Token':csrf }, body:form });
    if (response.status === 401) { location.href = '/login'; return; }
    if (!response.ok) return toast(t('restoreRejected'), true);
    const result = await response.json();
    if (!result.started || !result.restore_id) throw new Error();
    $('#restore-backup-file').value = '';
    $('#restore-key-fields').hidden = $('#restore-legacy-hint').hidden = true;
    $('#restore-status').textContent = t('backupRestoreStarted');
    toast(t('backupRestoreStarted'));
    await pollBackupJob('restore', result.restore_id);
  } catch { toast(t('backupStatusUnknown'), true); }
  finally { setBackupBusy(button, false); }
};

// Full migration archives carry the hub identity. They never enter Telegram's
// configuration, the legacy restore flow, local storage or a URL.
const migrationReasons = new Map([
  ['sessions','migrationSessions'], ['unknown_sessions','migrationUnknownSessions'],
  ['not_empty','migrationNotEmpty'], ['disk','migrationNoSpace'],
  ['hub_conflict','migrationConflict'], ['version','migrationVersion']
]);
const migrationCounters = {
  users:'migrationUsers', tunnels:'migrationTunnels', nodes:'migrationNodes', limits:'migrationLimits',
  usage_rows:'migrationTraffic', files:'migrationFiles', bytes:'migrationSize'
};
const migrationMax = 48 * 1024 * 1024 + 4096;
const validMigrationKey = text => Array.from(text).length >= 12 && validBackupPassphrase(text);
const nonnegativeCount = n => Number.isSafeInteger(n) && n >= 0;
let migrationReview = null;
let migrationTimer = null;
let migrationRevision = 0;
function migrationMessage(key, failed = false) {
  const status = $('#migration-status');
  status.dataset.tone = failed ? 'bad' : 'good';
  status.textContent = key ? t(key) : '';
  if (key && $('#migration').open) status.scrollIntoView({block:'nearest'});
}
function invalidateReview() {
  migrationRevision++;
  clearTimeout(migrationTimer);
  migrationReview = null;
  $('#migration-review').hidden = true;
  $('#migration-restore-key').value = '';
  $('#migration-restore').disabled = true;
  migrationMessage('');
}
function clearMigration() {
  invalidateReview();
  for (const el of $$('#migration input[type="password"], #migration-file')) el.value = '';
}
$('#migration').addEventListener('toggle', () => {
  if (!$('#migration').open) clearMigration();
});
for (const tab of $$('.migration-endpoints button')) {
  tab.onclick = () => {
    if (backupBusy || tab.getAttribute('aria-pressed') === 'true') return;
    clearMigration();
    for (const item of $$('.migration-endpoints button')) {
      item.setAttribute('aria-pressed', String(item === tab));
      document.getElementById(item.getAttribute('aria-controls')).hidden = item !== tab;
    }
  };
}
$('#migration-file').onchange = () => {
  $('#migration-key').value = '';
  invalidateReview();
};
$('#migration-key').oninput = invalidateReview;
function updateMigrationButton() {
  $('#migration-restore').disabled = !migrationReview?.ready || !validMigrationKey($('#migration-restore-key').value);
}
$('#migration-restore-key').oninput = updateMigrationButton;
function renderMigrationReview() {
  const report = migrationReview;
  if (!report) return;
  const heading = $('#migration-result');
  heading.textContent = t(report.ready ? 'migrationValid' : 'migrationBlocked');
  heading.dataset.tone = report.ready ? 'good' : 'bad';
  const rows = [['panelVersion', 'v' + report.panel_version]];
  for (const [field,key] of Object.entries(migrationCounters)) {
    rows.push([key,field === 'bytes' ? trafficText(report.bytes) : customerFormats().integer.format(report[field])]);
  }
  rows.push(['migrationHub',t(report.hub ? 'migrationIncluded' : 'migrationAbsent')]);
  $('#migration-stats').replaceChildren(...rows.map(([key,value]) => {
    const row = document.createElement('div');
    const label = document.createElement('dt');
    const count = document.createElement('dd');
    label.textContent = t(key);
    count.textContent = value;
    row.append(label,count);
    return row;
  }));
  const list = $('#migration-blockers');
  list.replaceChildren(...report.blockers.map(code => {
    const li = document.createElement('li');
    li.textContent = t(migrationReasons.get(code) || 'migrationInvalid');
    return li;
  }));
  list.hidden = report.ready;
  $('#migration-cutover').hidden = !report.ready;
  updateMigrationButton();
  $('#migration-hub-next').hidden = !report.hub;
  $('#migration-review').hidden = false;
}
async function migrationPost(action, body) {
  const headers = {'X-CSRF-Token':csrf};
  if (action === 'export') headers['Content-Type'] = 'application/json';
  const response = await fetch('/api/backups/migration/' + action, {
    method:'POST', cache:'no-store', redirect:'error', mode:'same-origin', headers, body
  });
  if (response.status === 401) { location.href = '/login'; throw new Error(); }
  if (!response.ok) {
    const code = (await response.json().catch(() => null))?.code;
    throw Object.assign(new Error(), {code});
  }
  if (action !== 'export') return response.json();
  if (response.headers.get('Content-Type')?.split(';')[0] !== 'application/octet-stream') throw new Error();
  const blob = await response.blob();
  const name = response.headers.get('Content-Disposition')?.match(/filename="(userrtm-migration-\d{8}-\d{6}\.ugbackup)"/);
  if (!blob.size || blob.size > migrationMax || !name) throw new Error();
  return {blob, name:name[1]};
}
$('#migration-export').onclick = async event => {
  if (backupBusy) return;
  const passphrase = $('#migration-new-key').value;
  if (!validMigrationKey(passphrase)) return migrationMessage('migrationRules',true);
  if (passphrase !== $('#migration-repeat-key').value) return migrationMessage('backupKeyMismatch',true);
  clearMigration();
  const revision = migrationRevision;
  const button = event.currentTarget;
  setBackupBusy(button,true);
  try {
    const result = await migrationPost('export', JSON.stringify({passphrase}));
    if (revision !== migrationRevision) return;
    const link = document.createElement('a');
    link.href = URL.createObjectURL(result.blob);
    link.download = result.name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    migrationMessage('migrationDownloaded');
  } catch {
    if (revision === migrationRevision) migrationMessage('migrationExportError',true);
  } finally { setBackupBusy(button,false); }
};
function migrationForm(file, key) {
  const body = new FormData();
  body.append('backup',file,file.name);
  body.append('passphrase',key);
  return body;
}
$('#migration-preview').onclick = async event => {
  if (backupBusy) return;
  invalidateReview();
  const file = $('#migration-file').files?.[0];
  if (!file?.size || file.size > migrationMax || !/\.ugbackup$/i.test(file.name)) return migrationMessage('migrationInvalid',true);
  const key = $('#migration-key');
  if (!validMigrationKey(key.value)) return migrationMessage('migrationRules',true);
  const body = migrationForm(file,key.value);
  key.value = '';
  const revision = migrationRevision;
  const button = event.currentTarget;
  setBackupBusy(button,true);
  try {
    const data = await migrationPost('preview',body);
    if (revision !== migrationRevision || file !== $('#migration-file').files[0]) return;
    if (!Array.isArray(data.blockers) || data.ready !== !data.blockers.length ||
        typeof data.hub !== 'boolean' || !/^\d+\.\d+\.\d+$/.test(data.panel_version) ||
        !Object.keys(migrationCounters).every(field => nonnegativeCount(data[field])) ||
        (data.ready && !/^[0-9a-f]{64}$/.test(data.token))) throw new Error();
    // Keep only the proof and public counters. Do not retain a passphrase.
    migrationReview = {file, ready:data.ready, blockers:data.blockers, token:data.token, hub:data.hub,
      panel_version:data.panel_version};
    for (const field of Object.keys(migrationCounters)) migrationReview[field] = data[field];
    renderMigrationReview();
    $('#migration-review').focus();
    if (data.ready) migrationTimer = setTimeout(() => {
      invalidateReview();
      migrationMessage('migrationExpired',true);
    }, 600000);
  } catch {
    if (revision === migrationRevision) migrationMessage('migrationInvalid',true);
  } finally { setBackupBusy(button,false); }
};
$('#migration-restore').onclick = async event => {
  const review = migrationReview;
  const stillReady = () => review?.ready && review === migrationReview &&
    review.file === $('#migration-file').files[0] && !backupBusy;
  if (!stillReady()) return;
  const key = $('#migration-restore-key');
  if (!validMigrationKey(key.value)) return migrationMessage('migrationRules',true);
  const button = event.currentTarget;
  if (!await askAction({title:'migrationApply', message:t('migrationOffline') + '\n\n' + t('migrationConfirm'), danger:true})
      || !stillReady() || !validMigrationKey(key.value)) return;
  const body = migrationForm(review.file,key.value);
  body.append('token',review.token);
  body.append('confirm','true');
  clearMigration();
  setBackupBusy(button,true);
  try {
    const result = await migrationPost('restore',body);
    if (result.started !== true || !/^[0-9a-f]{16}$/.test(result.restore_id)) throw new Error();
    migrationMessage('backupRestoreStarted');
    await pollBackupJob('restore', result.restore_id, $('#migration-status'));
  } catch (error) {
    migrationMessage(error.code === 'migration_stale' ? 'migrationExpired' :
      error.code === 'migration_invalid' ? 'migrationInvalid' : 'backupStatusUnknown',true);
  } finally {
    setBackupBusy(button,false);
    button.disabled = true;
  }
};

let storage = null;
let storageBusy = false;
function renderStorage() {
  if (!storage) return;
  const diskText = prefix => fill('storageSpace',{free:trafficText(storage[prefix+'free_bytes']),
    total:trafficText(storage[prefix+'total_bytes'])});
  const hasDisk = prefix => ['free_bytes','total_bytes','used_bytes'].every(k => nonnegativeCount(storage[prefix+k])) &&
    storage[prefix+'total_bytes'] > 0 && typeof storage[prefix+'warning'] === 'boolean';
  const main = hasDisk('main_') ? 'main_' : '';
  $('#storage-space').textContent = (main ? t('storageMain')+' · ' : '') + diskText(main);
  const volumes = $('#storage-volumes');
  volumes.replaceChildren();
  const low = main && storage.main_warning ? [t('storageMain')] : [];
  for (const [prefix, label] of [['data_','storageData'],['backup_','storageBackup'],['staging_','storageStaging']]) {
    if (!hasDisk(prefix)) continue;
    const row = document.createElement('div');
    row.textContent = t(label)+' · '+diskText(prefix);
    if (storage[prefix+'warning']) {
      row.dataset.tone = 'bad';
      low.push(t(label));
    }
    volumes.append(row);
  }
  volumes.hidden = !volumes.childElementCount;
  $('#storage-summary').textContent = fill('storageSummary',{count:customerFormats().integer.format(storage.snapshot_count),
    size:trafficText(storage.snapshot_bytes)});
  const meter = $('#storage-meter');
  meter.max = storage[main+'total_bytes'];
  meter.value = storage[main+'used_bytes'];
  meter.dataset.tone = storage[main+'warning'] ? 'bad' : '';
  $('#storage-usage').hidden = false;
  const local = $('#storage-local');
  local.hidden = !['local_count','local_bytes','local_zip_count'].every(k => nonnegativeCount(storage[k]));
  local.textContent = local.hidden ? '' : fill('storageLocal', {count:storage.local_count,
    size:trafficText(storage.local_bytes),zip:storage.local_zip_count});
  if (!local.hidden && nonnegativeCount(storage.local_encrypted_count)) {
    local.textContent += ' · ' + fill('storageEncrypted',{count:storage.local_encrypted_count});
  }
  const protection = $('#storage-protection');
  const policies = {encrypted:'storageKeyReady',private:'storageKeyMissing',unavailable:'storageKeyUnavailable'};
  const policy = storage.local_protection;
  protection.hidden = !Object.hasOwn(policies,policy);
  protection.dataset.tone = policy === 'unavailable' ? 'bad' : '';
  protection.textContent = protection.hidden ? '' : t(policies[policy]) +
    (!local.hidden && storage.local_zip_count ? ' '+t('storageExistingZip') : '');
  if (!protection.hidden && nonnegativeCount(storage.local_quarantine_count) && storage.local_quarantine_count > 0) {
    protection.textContent += ' '+fill('storageQuarantine',{count:storage.local_quarantine_count});
  }
  $('#storage-key').hidden = protection.hidden || (policy === 'encrypted' && !storage.local_zip_count);
  const kinds = {customer:'capacityCustomer', ordinary:'capacityOrdinary', links:'capacityLinks',
    file:'capacityFile', expanded:'capacityExpanded', zip:'capacityZip'};
  const key = storage.capacity_kind;
  const estimate = $('#storage-capacity');
  estimate.hidden = !Object.hasOwn(kinds,key) || !nonnegativeCount(storage.capacity_percent) ||
    !nonnegativeCount(storage.capacity_remaining);
  const warnings = storage.warning ? [[...low, t('storageWarning')].join(' · ')] : [];
  estimate.textContent = '';
  if (!estimate.hidden) {
    const kind = t(kinds[key]);
    const left = ['file','expanded','zip'].includes(key) ? trafficText(storage.capacity_remaining)
      : customerFormats().integer.format(storage.capacity_remaining);
    estimate.textContent = fill('capacityEstimate',{kind,percent:storage.capacity_percent,left});
    if (storage.capacity_warning) warnings.push(fill('capacityWarning',{kind}));
  } else if (storage.capacity_warning) warnings.push(t('capacityUnknown'));
  $('#storage-alert-text').textContent = $('#storage-warning').textContent = warnings.join(' ');
  $('#storage-alert').hidden = $('#storage-warning').hidden = !warnings.length;
}
async function loadStorage(save = false) {
  if (storageBusy) return;
  const select = $('#storage-keep');
  const keep = Number(select.value);
  const button = $(save ? '#storage-save' : '#storage-refresh');
  if (save && (!storage || keep === storage.keep || !select.value)) return;
  storageBusy = true;
  select.disabled = $('#storage-save').disabled = $('#storage-refresh').disabled = true;
  setBusy(button,true);
  const status = $('#storage-status');
  status.textContent = '';
  try {
    const result = await api('/api/versions/storage',save ? 'POST' : 'GET',save ? {keep} : undefined);
    if (!['free_bytes','total_bytes','used_bytes','snapshot_count','snapshot_bytes'].every(k => nonnegativeCount(result[k])) ||
        result.total_bytes < 1 || typeof result.warning !== 'boolean' ||
        ![0,3,5,10,20,30].includes(result.keep) || (save && result.keep !== keep)) throw new Error();
    storage = result;
    select.value = String(storage.keep);
    renderStorage();
    if (save) {
      status.dataset.tone = 'good';
      status.textContent = t('storageSaved');
    }
  } catch {
    storage = null;
    $('#storage-usage').hidden = true;
    $('#storage-alert').hidden = $('#storage-warning').hidden = true;
    status.dataset.tone = 'bad';
    status.textContent = t('storageFailed');
  } finally {
    storageBusy = false;
    setBusy(button,false);
    select.disabled = !storage;
    $('#storage-save').disabled = true;
    $('#storage-refresh').disabled = false;
  }
}
$('#storage-refresh').onclick = () => loadStorage();
$('#storage-save').onclick = () => loadStorage(true);
$('#storage-keep').onchange = event => {
  $('#storage-save').disabled = !storage || storageBusy || Number(event.target.value) === storage.keep;
  $('#storage-status').textContent = '';
};

let cachedSnapshots = null;
let rollbackPending = false;
function lockRollback(busy) {
  rollbackPending = busy;
  for (const button of $$('#snapshot-list .rollback-button')) button.disabled = busy || iosRelayApplying();
  renderIosRelay();
}
function renderSnapshots(snapshots) {
  const box = $('#snapshot-list');
  const expanded = Boolean(box.querySelector('.history-more[open]'));
  box.innerHTML = snapshots.length ? compactHistory(snapshots.map(item => `<div class="snapshot-row"><span><strong>v${escapeHtml(item.version)}</strong><small>${escapeHtml(item.name)}</small></span><button type="button" class="button ghost rollback-button" data-snapshot="${escapeHtml(item.id)}">${escapeHtml(t('rollbackButton'))}</button></div>`), expanded) : `<p class="muted">${escapeHtml(t('noSnapshots'))}</p>`;
  lockRollback(rollbackPending);
  $$('#snapshot-list .rollback-button').forEach(button => button.onclick = async () => {
      if (rollbackPending || iosRelayApplying() || !await askAction({title:'rollbackButton',
          message:t('confirmRollback'), danger:true}) || rollbackPending || iosRelayApplying() || !button.isConnected) return;
      lockRollback(true);
      setBusy(button, true);
      try {
        const {started_at} = await api('/api/versions/rollback', 'POST', { snapshot_id:button.dataset.snapshot });
        toast(t('rollbackStarted'));
        await pollRollback(started_at);
      } catch (error) { toast(error.message, true); }
      finally { setBusy(button, false); lockRollback(false); }
  });
}
let snapshotsRequest = null;
async function loadSnapshots() {
  if (snapshotsRequest) return snapshotsRequest;
  void loadStorage();
  const button = $('#refresh-snapshots');
  setBusy(button, true);
  snapshotsRequest = (async () => {
    try {
      const { snapshots = [] } = await api('/api/versions/snapshots');
      cachedSnapshots = snapshots;
      renderSnapshots(snapshots);
    } catch (error) {
      if (cachedSnapshots === null) $('#snapshot-list').textContent = error.message;
      else toast(error.message, true);
    } finally {
      setBusy(button, false);
      snapshotsRequest = null;
    }
  })();
  return snapshotsRequest;
}
function $$(selector) { return [...document.querySelectorAll(selector)]; }
async function pollRollback(startedAt) {
  // Restarting the panel can drop requests. Only retry the status GET, and
  // never overlap it with another poll or repeat the destructive POST.
  const until = Date.now() + 300000;
  let reconnecting = false;
  for (let attempt = 0; attempt < 120 && Date.now() < until; attempt++) {
    await new Promise(resolve => setTimeout(resolve, 2500));
    const request = new AbortController();
    const timeout = setTimeout(() => request.abort(), 10000);
    try {
      const {status} = await api('/api/update/status', 'GET', undefined, {signal:request.signal});
      if (!status || status.run_id || (startedAt && !(status.updated_at >= startedAt))) continue;
      reconnecting = false;
      if (status.phase === 'rolled_back') return location.reload();
      if (['failed','interrupted'].includes(status.phase)) return toast(status.error || t('rollbackFailed'), true);
    } catch {
      if (!reconnecting) toast(t('updateReconnecting'));
      reconnecting = true;
    } finally { clearTimeout(timeout); }
  }
  toast(t('backupStatusUnknown'), true);
}
$('#refresh-snapshots').onclick = loadSnapshots;
async function pollBackupJob(kind, id, resultElement) {
  const restore = kind === 'restore';
  const display = resultElement || $(restore ? '#restore-status' : '#backup-status');
  for (let attempt = 0; attempt < 120; attempt++) {
    await new Promise(resolve => setTimeout(resolve, 2500));
    try {
      const state = await api('/api/maintenance');
      const status = state[kind + '_status'];
      if (state.telegram_backup?.summary) renderBackupSummary(state.telegram_backup);
      if (status?.id !== id) continue;  // Ignore a different worker's result.
      if (status.phase === 'failed') {
        display.dataset.tone = 'bad';
        const reason = { restore_capacity:'restoreCapacity', restore_rolled_back:'restoreRolledBack', rollback_failed:'restoreNeedsHelp',
          encryption_required:'backupKeyNeeded' }[status.error_code] || backupErrors.get(status.error_code);
        display.textContent = t(reason || (restore ? 'backupRestoreFailed' : 'backupFailed'));
        toast(display.textContent, true);
        return;
      }
      if (status.phase === (restore ? 'restored' : 'sent')) {
        display.dataset.tone = 'good';
        display.textContent = t(restore ? 'backupRestored' : 'backupSentToast');
        toast(display.textContent);
        if (restore) setTimeout(() => location.reload(), 1500);
        return;
      }
    } catch { /* The panel may be restarting. Wait for its own worker's result. */ }
  }
  display.dataset.tone = 'bad';
  display.textContent = t('backupStatusUnknown');
  toast(display.textContent, true);
}

function updateEndpointChoice() {
  const choice = $('#active-endpoint');
  choice.disabled = !$('#backup-host').value.trim();
  if (choice.disabled) choice.value = 'primary';
}
$('#backup-host').oninput = $('#backup-host').onchange = updateEndpointChoice;

$('#save-profile-settings').onclick = async (event) => {
  const button = event.currentTarget;
  const subscriptionBase = $('#subscription-base');
  if (!subscriptionBase.reportValidity()) return;
  updateEndpointChoice();
  setBusy(button, true);
  const body = {
    subscription_base_url:subscriptionBase.value.trim(),
    primary_host:$('#primary-host').value.trim(), primary_port:Number($('#primary-port').value),
    backup_host:$('#backup-host').value.trim(), backup_port:Number($('#backup-port').value),
    active_endpoint:$('#active-endpoint').value
  };
  try { await api('/api/profile-settings', 'POST', body); toast(t('serversSaved')); await load(); await loadDiagnosticTargets(); }
  catch (error) { toast(error.message, true); }
  finally { setBusy(button, false); }
};

$('#check-config').onclick = async (event) => {
  const button = event.currentTarget;
  setBusy(button, true);
  try { await api('/api/check', 'POST', {}); toast(t('configValid')); }
  catch (error) { toast(error.message, true); }
  finally { setBusy(button, false); }
};

$('#restart-service').onclick = async (event) => {
  const button = event.currentTarget;
  if (!await askAction({ title:'restartVpn', message:t('confirmRestart'), confirmLabel:'restartVpn', danger:true })) return;
  setBusy(button, true);
  try { await api('/api/restart', 'POST', {}); toast(t('vpnRestarted')); setTimeout(load, 1000); }
  catch (error) { toast(error.message, true); }
  finally { setTimeout(() => setBusy(button, false), 1200); }
};

$('#admin-password-form').onsubmit = async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('[type="submit"]');
  const formData = new FormData(form);
  setBusy(button, true);
  try {
    await api('/api/admin/password', 'POST', { current:formData.get('current'), new:formData.get('new') });
    form.reset();
    toast(t('adminSignInAgain'));
    setTimeout(() => { location.href = '/login'; }, 1400);
  } catch (error) { toast(error.message, true); setBusy(button, false); }
};

$('#refresh').onclick = () => load();
async function runCustomerRefresh(manual = false) {
  if (presenceDialog.open) return refreshPresence();
  const button = $('#refresh-customers');
  if (button.disabled || document.hidden || !cachedState || !['customers','overview'].includes(document.body.dataset.view)) return;
  setBusy(button, true);
  button.setAttribute('aria-busy', 'true');
  const visibleFeedback = new Promise(resolve => setTimeout(resolve, 750));
  try {
    const [synced, live] = await Promise.all([
      syncCustomers({ force:manual, reportError:manual }),
      refreshTelemetry(),
    ]);
    if (manual && synced) {
      const message = t('customersRefreshed');
      toast(live ? message : `${message} ${t('telemetryUnavailable')}.`, !live);
    }
  } finally {
    await visibleFeedback;
    button.removeAttribute('aria-busy');
    setBusy(button, false);
  }
}
function refreshChoiceLabel(seconds) {
  return seconds === 0 ? t('refreshManual') : seconds === 60 ? t('refreshMinute') : fill('refreshSeconds', { count:seconds });
}
function renderRefreshMenu() {
  const menu = $('#customer-refresh-menu');
  $('#refresh-options-current').textContent = fill('refreshCurrent', { value:refreshChoiceLabel(customerRefreshSeconds) });
  $('#refresh-options-toggle').title = t('autoRefresh');
  $('#refresh-options-toggle').setAttribute('aria-label', t('autoRefresh'));
  for (const button of menu.querySelectorAll('[data-refresh-seconds]')) {
    const seconds = Number(button.dataset.refreshSeconds);
    button.querySelector('span').textContent = refreshChoiceLabel(seconds);
    button.setAttribute('aria-pressed', String(seconds === customerRefreshSeconds));
  }
}
function closeRefreshMenu() {
  $('#customer-refresh-menu').hidden = true;
  $('#refresh-options-toggle').setAttribute('aria-expanded', 'false');
}
function startCustomerRefresh() {
  clearInterval(customerRefreshTimer);
  armStaleTimer();
  customerRefreshTimer = customerRefreshSeconds ? setInterval(() => { void runCustomerRefresh(false); }, customerRefreshSeconds * 1000) : null;
}
$('#refresh-customers').onclick = () => runCustomerRefresh(true);
$('#refresh-options-toggle').onclick = () => {
  const menu = $('#customer-refresh-menu');
  menu.hidden = !menu.hidden;
  $('#refresh-options-toggle').setAttribute('aria-expanded', String(!menu.hidden));
  if (!menu.hidden) {
    menu.style.left = '0';
    const bounds = menu.getBoundingClientRect();
    menu.style.left = `${Math.max(12-bounds.left,Math.min(0,window.innerWidth-12-bounds.right))}px`;
  }
};
$('#refresh-options-now').onclick = () => { closeRefreshMenu(); void runCustomerRefresh(true); };
$('#customer-refresh-menu').onclick = event => {
  const choice = event.target.closest('[data-refresh-seconds]');
  if (!choice) return;
  const seconds = Number(choice.dataset.refreshSeconds);
  if (!refreshChoices.includes(seconds)) return;
  customerRefreshSeconds = seconds;
  localStorage.setItem('oc-customer-refresh', String(seconds));
  renderRefreshMenu();
  startCustomerRefresh();
  closeRefreshMenu();
};
document.addEventListener('click', event => { if (!event.target.closest('.customer-refresh-group')) closeRefreshMenu(); });
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !$('#customer-refresh-menu').hidden) {
    closeRefreshMenu(); $('#refresh-options-toggle').focus();
  }
});
let updateInfo = null;
let updateJob = null;
let checkingRelease = false;
let requestingUpdate = false;
let monitoringUpdate = false;
let iosRelayState = null;
let iosRelayBusy = '';
let iosRelayFailed = false;
const iosRelayApplying = () => iosRelayBusy === 'install' || iosRelayBusy === 'rollback';
function renderIosRelay() {
  const state = iosRelayState;
  const blocked = Boolean(iosRelayBusy || requestingUpdate || monitoringUpdate || rollbackPending || updateJob?.phase === 'running');
  $('#ios-relay-refresh').disabled = blocked;
  const button = $('#ios-relay-action');
  button.disabled = blocked || !state?.eligible || (state.active && !state.backup);
  button.dataset.i18n = state?.active ? 'iosRelayRollback' : 'iosRelayInstall';
  button.textContent = t(button.dataset.i18n);
  const status = $('#ios-relay-status');
  status.className = iosRelayFailed ? 'notice warning' : '';
  status.textContent = iosRelayFailed ? t('iosRelayFailed') : iosRelayBusy ? t('loading') : state?.message || '';
  const meta = $('#ios-relay-meta');
  meta.textContent = [state?.backup && t('backup') + ' ' + state.backup, state?.digest].filter(Boolean).join(' · ');
  meta.hidden = !meta.textContent;
}

async function loadIosRelay(action = 'status') {
  if (!$('#settings-update').open || iosRelayBusy || $('#ios-relay-refresh').disabled) return;
  const path = '/api/update/ios-relay';
  const result = $('#ios-relay-result');
  result.textContent = '';
  result.hidden = true;
  iosRelayState = null;
  iosRelayFailed = false;
  iosRelayBusy = action;
  lockRollback(rollbackPending);
  $('#install-update').disabled = iosRelayApplying();
  try {
    if (iosRelayApplying()) {
      const applied = await api(path, 'POST', {action});
      if (applied.active !== (action === 'install') || !applied.message) throw new Error();
      result.textContent = [applied.message, applied.backup].filter(Boolean).join(' · ');
      result.hidden = false;
      if (!$('#settings-update').open) return;
    }
    const state = await api(path);
    if (typeof state?.active !== 'boolean' || typeof state.eligible !== 'boolean' || !state.message) throw new Error();
    iosRelayState = state;
  } catch {
    iosRelayFailed = true;
  } finally {
    iosRelayBusy = '';
    $('#install-update').disabled = false;
    lockRollback(rollbackPending);
  }
}
$('#ios-relay-refresh').onclick = () => loadIosRelay();
$('#ios-relay-action').onclick = async () => {
  const button = $('#ios-relay-action');
  if (button.disabled) return;
  const state = iosRelayState;
  const confirmed = await askAction({
    title:'iosRelayTitle', confirmLabel:button.dataset.i18n, danger:state.active,
    message:t(state.active ? 'iosRelayRestore' : 'iosRelayConfirm') + ' ' + t('iosRelayHint')
  });
  if (confirmed && state === iosRelayState && !button.disabled) {
    await loadIosRelay(state.active ? 'rollback' : 'install');
  }
};
let updateConnection = '';
let diagnosticsReport = null;
let diagnosticGeneration = 0;
const shownVersion = document.querySelector('meta[name="panel-version"]').content;
const updateStages = new Map([
  ['checking', 'stageChecking'], ['downloading', 'stageDownloading'], ['validating', 'stageValidating'],
  ['installing', 'stageInstalling'], ['restarting', 'stageRestarting'], ['health', 'stageHealth']
]);

function renderUpdateJob() {
  const status = updateJob || {};
  const phase = requestingUpdate ? 'queued' : status.phase || 'idle';
  const meter = $('#update-progress');
  const box = $('#update-job');
  box.dataset.phase = phase;
  box.classList.toggle('hidden', phase === 'idle' && !updateConnection);

  let text = '';
  meter.hidden = !['queued', 'running', 'installed'].includes(phase);
  meter.removeAttribute('value');
  if (phase === 'queued') {
    text = t('stageQueued');
  } else if (phase === 'running') {
    const index = [...updateStages.keys()].indexOf(status.stage);
    if (index >= 0) {
      meter.value = index;
      text = fill('updateStep', { step:index + 1, total:updateStages.size, label:t(updateStages.get(status.stage)) });
    } else {
      text = t(status.stage === 'rollback' ? 'stageRollback' : 'updateRunning');
    }
  } else if (phase === 'installed') {
    meter.value = updateStages.size;
    text = fill('updateInstalled', { version:status.version || shownVersion });
  } else if (phase === 'current') {
    text = fill('upToDate', { version:status.version || shownVersion });
  } else if (phase === 'failed') {
    text = status.version ? fill('updateFailed', { version:status.version }) : t('updateFailedGeneric');
  } else if (phase === 'interrupted') {
    text = t('updateInterrupted');
  }

  const step = $('#update-step');
  if (step.textContent !== text) step.textContent = text;
  step.title = status.error || '';
  $('#update-reconnecting').textContent = updateConnection ? t(updateConnection) : '';
}

function updateWarning(status) {
  if (status?.stage === 'rollback' && status.phase === 'failed') return t('rollbackFailed');
  if (status?.phase === 'interrupted') return t('updateInterrupted');
  if (status?.phase === 'failed') return t('updateFailedGeneric');
  return '';
}

function renderUpdate() {
  const running = requestingUpdate || updateJob?.phase === 'running';
  $('#refresh-customers').classList.toggle('panel-updating', running && updateConnection !== 'updateTimeout');
  const available = updateInfo?.available && !running && !checkingRelease;
  const banner = $('#update-banner');
  const install = $('#install-update');
  const warning = updateWarning(updateJob);
  banner.classList.toggle('hidden', !available);
  const retry = warning && updateJob.stage !== 'rollback';
  banner.textContent = available ? (retry ? t('retryUpdate') : fill('updateBanner', { version:updateInfo.latest })) : '';
  install.textContent = t(retry ? 'retryUpdate' : 'installUpdate');
  install.classList.toggle('hidden', !available);
  setBusy($('#check-update'), checkingRelease);
  $('#check-update').disabled = running || checkingRelease;
  let message = t('checkingUpdate');
  if (running) message = fill('installedVersion', { version:shownVersion });
  else if (checkingRelease) message = t('checkingUpdate');
  else if (warning) message = warning + (available ? ' ' + fill('releaseInfo', { current:updateInfo.current, latest:updateInfo.latest }) : '');
  else if (available) message = fill('releaseInfo', { current:updateInfo.current, latest:updateInfo.latest });
  else if (updateInfo?.latest) message = fill('upToDate', { version:updateInfo.current });
  else if (updateInfo) message = fill('releaseUnavailable', { version:updateInfo.current || shownVersion });
  settingStatus('settings-update', available ? banner.textContent : running ? t('updateRunning') : 'v'+shownVersion, warning ? 'warn' : available ? 'good' : '');
  $('#update-details').textContent = message;
  $('#update-checked-at').textContent = updateInfo?.checked_at
    ? fill('checkedAt', { time:new Date(updateInfo.checked_at * 1000).toLocaleTimeString(locale()) }) : '';
  renderUpdateJob();
  renderIosRelay();
}

async function refreshUpdate(manual = false, showResult = true) {
  if (checkingRelease) return;
  checkingRelease = true;
  if (manual || !updateInfo) renderUpdate();
  let error = '';
  try {
    const result = await api(manual ? '/api/update?refresh=1' : '/api/update');
    if (manual || !updateInfo || result.checked_at >= (updateInfo.checked_at || 0)) {
      updateInfo = result;
      if (document.body.dataset.view === 'nodes') renderNodes();
    }
    if (!monitoringUpdate && !requestingUpdate && !rollbackPending && result.status) {
      updateJob = result.status;
      if (updateJob.phase === 'running') void watchUpdate();
    }
    if (manual && showResult) {
      const warning = updateWarning(result.status);
      const key = result.available ? 'releaseInfo' : result.latest ? 'upToDate' : 'releaseUnavailable';
      toast(warning || fill(key, { current:result.current, latest:result.latest, version:result.current }), Boolean(warning) || !result.latest);
    }
  } catch (failure) {
    // A previous offer is stale after a failed verification.
    updateInfo = { current:shownVersion, latest:null, available:false };
    if (document.body.dataset.view === 'nodes') renderNodes();
    error = failure.message;
    if (manual) toast(error, true);
  }
  finally {
    checkingRelease = false;
    renderUpdate();
    if (error && !requestingUpdate && (manual || !updateInfo)) $('#update-details').textContent = error;
  }
}

async function watchUpdate(previous = null) {
  if (monitoringUpdate) return;
  monitoringUpdate = true;
  try {
    for (let attempt = 0; attempt < 120; attempt++) {
      try {
        const {status, current} = await api('/api/update/status');
        updateConnection = '';
        const isNew = status.run_id
          ? status.run_id !== previous?.run_id
          : (status.updated_at || 0) > (previous?.updated_at || 0) || status.phase === 'running';
        if (status.phase !== 'idle' && (!previous || isNew)) {
          previous = null;
          requestingUpdate = false;
          updateJob = status;
          // A page reopened during a rollback resumes through this watcher.
          if (status.phase === 'rolled_back') return location.reload();
          if (status.phase === 'installed' || status.phase === 'current') {
            updateInfo = {...updateInfo, current, latest:current, available:false};
            renderUpdate();
            if (current !== shownVersion) location.reload();
            else toast($('#update-step').textContent);
            return;
          }
          if (status.phase === 'failed' || status.phase === 'interrupted') {
            renderUpdate();
            toast($('#update-step').textContent, true);
            return;
          }
        }
      } catch { updateConnection = 'updateReconnecting'; }
      renderUpdate();
      await new Promise(resolve => setTimeout(resolve, 2500));
    }
    updateConnection = 'updateTimeout';
  } finally {
    requestingUpdate = false;
    monitoringUpdate = false;
    renderUpdate();
  }
}

$('#update-banner').onclick = () => {
  openSetting('settings-update');
  $('#update-details').scrollIntoView({ block:'center', behavior:'smooth' });
};
$('#check-update').onclick = () => refreshUpdate(true);
$('#install-update').onclick = async () => {
  if (!updateInfo?.available || checkingRelease || requestingUpdate || monitoringUpdate || iosRelayApplying()) return;
  const previous = updateJob || {};
  requestingUpdate = true;
  updateConnection = '';
  renderUpdate();
  try { await api('/api/update', 'POST', {}); await watchUpdate(previous); }
  catch (error) {
    requestingUpdate = false;
    renderUpdate();
    toast(error.message, true);
  }
};

function renderDiagnosticTargets() {
  const control = $('#diagnostic-target');
  if (!diagnosticTargets) return;
  const fallback = new Option(t('testLocal'), 'local');
  control.replaceChildren(...Object.entries(diagnosticTargets).map(([id, server]) => {
    const role = id === 'local' ? t('testLocal') : id === 'backup' ? t('backup') : id === 'primary' ? t('primary') : server.name;
    return new Option(server.host ? `${role} · ${server.host}:${server.port}` : role, id);
  }));
  if (!control.options.length) control.add(fallback);
  if (!Object.hasOwn(diagnosticTargets, selectedDiagnosticTarget) && selectedDiagnosticTarget !== 'local') {
    selectedDiagnosticTarget = 'local';
    clearDiagnostics();
  }
  control.value = selectedDiagnosticTarget;
}

async function loadDiagnosticTargets(target = selectedDiagnosticTarget) {
  selectedDiagnosticTarget = target;
  diagnosticTargetRequest ||= api('/api/diagnostics/targets');
  try {
    const next = await diagnosticTargetRequest;
    const previous = diagnosticTargets?.[selectedDiagnosticTarget];
    const current = next[selectedDiagnosticTarget];
    if (previous && (previous.host !== current?.host || previous.port !== current?.port)) clearDiagnostics();
    diagnosticTargets = next;
    renderDiagnosticTargets();
  }
  catch (error) { toast(error.message, true); }
  finally { diagnosticTargetRequest = null; }
}

$('#diagnostic-target').onchange = (event) => {
  selectedDiagnosticTarget = event.target.value;
  clearDiagnostics();
};

function clearDiagnostics() {
  diagnosticGeneration++;
  diagnosticsReport = null;
  gatewayMeasurement = null;
  renderDiagnostics();
}

// Settings directory. Only translated control labels are searchable, never form
// values, event text, server names or secrets.
// Separate confirmation and endpoint. Never save network fields or an open draft here.
{
  const read = $('#customer-link-read'), edit = $('#customer-link-edit'), status = $('#customer-link-status');
  let view = null;
  function label(element, key) {
    element.dataset.i18n = key;
    element.textContent = t(key);
  }
  async function policy(change) {
    if (read.disabled || (change && !view)) return;
    read.disabled = edit.disabled = true;
    try {
      let body = {action:'status'};
      if (change) {
        const title = view.enabled ? 'linkDisable107' : 'linkEnable107';
        const message = [t('linkScope107'), !view.enabled && t('linkWarn107'), t('pilotKeep')].filter(Boolean).join('\n\n');
        if (!await askAction({title, message, approveLabel:title}) || !$('#settings-sub').open) return;
        body = {action:view.enabled ? 'disable' : 'enable', revision:view.revision};
      }
      const result = await api('/api/customer-link-policy','POST',body);
      if (typeof result?.enabled !== 'boolean' || typeof result.revision !== 'string' ||
          !/^[a-f0-9]{64}$/.test(result.revision) ||
          (change && (result.enabled === view.enabled || result.revision === view.revision))) throw new Error();
      view = result;
      label(status, view.enabled ? 'linkOn107' : 'linkOff107');
      label(edit, view.enabled ? 'linkDisable107' : 'linkEnable107');
      edit.className = 'button ' + (view.enabled ? 'ghost' : 'primary');
    } catch {
      view = null;
      label(status,'linkError107');
    } finally {
      read.disabled = false;
      edit.hidden = edit.disabled = !view;
    }
  }
  read.onclick = () => policy(false);
  edit.onclick = () => policy(true);
}

const settingGroups = Array.from(document.querySelectorAll('#settings-groups > details'));
const retentionChoice = $('#retention-days');
const retentionKeys = {0:'retentionManual', 3:'retentionThree', 7:'retentionSeven'};
let retentionBusy = false, retentionView = null;
function validRetention(view) {
  return view && [0,3,7].includes(view.days) && Number.isSafeInteger(view.due3) &&
    Number.isSafeInteger(view.due7) && view.due3 >= view.due7 && view.due7 >= 0;
}
function retentionMessage(view, days) {
  if (!days) return t(view.days ? 'retentionCancel' : 'retentionStop');
  return fill('retentionDue',{count:view['due' + days]});
}
function renderRetention(view) {
  const ready = validRetention(view);
  if (ready && (!retentionView || view.days !== retentionView.days)) retentionChoice.value = String(view.days);
  retentionView = ready ? view : null;
  const days = Number(retentionChoice.value);
  retentionChoice.disabled = retentionBusy || !ready;
  $('#retention-save').disabled = retentionBusy || !ready || view.days === days;
  settingStatus('settings-retention', ready ? t(retentionKeys[view.days]) : '—');
  $('#retention-impact').textContent = ready ? retentionMessage(view,days) : t('retentionFailed');
}
retentionChoice.onchange = () => renderRetention(retentionView);
$('#retention-form').onsubmit = async event => {
  event.preventDefault();
  const current = retentionView, days = Number(retentionChoice.value);
  if (retentionBusy || !current || current.days === days || ![0,3,7].includes(days)) return;
  retentionBusy = true;
  renderRetention(current);
  try {
    const message = t('retentionTitle') + ' · ' + t(retentionKeys[days]) + '\n\n' + retentionMessage(current, days);
    if (!await askAction({title:'confirmAction', message, danger:days !== 0})) return;
    const result = await api('/api/settings/expiry-retention','POST',{
      days, expected_days:current.days, due:days ? current['due' + days] : 0
    });
    if (!validRetention(result) || result.days !== days) throw new Error(t('retentionFailed'));
    cachedState.expiry_retention = result;
    retentionView = result;
    retentionChoice.value = String(days);
    toast(t('retentionSaved'));
  } catch (error) {
    if (error.code === 'retention_changed') await load();
    toast(error.message, true);
  } finally {
    retentionBusy = false;
    renderRetention(retentionView);
  }
};
const settingSearch = $('#settings-search');
function settingText(text) {
  return text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replaceAll('ı','i').trim();
}
function searchSettings() {
  const terms = settingText(settingSearch.value).split(/\s+/).filter(Boolean);
  let matches = 0;
  for (const group of settingGroups) {
    let hidden = false;
    if (terms.length) {
      const labels = Array.from(group.querySelectorAll('[data-i18n]'), el => t(el.dataset.i18n));
      if (group.id === 'vpn-health') labels.push('CPU RAM TCP TLS');
      const index = settingText(labels.join(' '));
      hidden = !terms.every(term => index.includes(term));
    }
    if (group.hidden !== hidden) group.hidden = hidden;
    if (hidden) group.open = false;
    else matches++;
  }
  const empty = $('#settings-empty');
  if (empty.hidden !== (matches !== 0)) empty.hidden = matches !== 0;
}
settingSearch.oninput = searchSettings;
settingSearch.onkeydown = event => {
  if (event.key === 'Enter' && !event.isComposing) {
    event.preventDefault();
    const matches = settingGroups.filter(el => !el.hidden);
    const query = settingText(settingSearch.value);
    const exact = matches.find(el => settingText(el.querySelector('summary [data-i18n]').textContent) === query);
    if (exact || matches.length === 1) openSetting((exact || matches[0]).id);
  }
};
function openSetting(id, target) {
  const group = document.getElementById(id);
  settingSearch.value = '';
  searchSettings();
  if (document.body.dataset.view !== 'settings') showView('settings');
  group.open = true;
  group.firstElementChild.focus({preventScroll:true});
  group.scrollIntoView({block:'start'});
  if (target) {
    const element = document.getElementById(target);
    if (element.getClientRects().length) {
      element.tabIndex = -1;
      element.focus({preventScroll:true});
      element.scrollIntoView({block:'start'});
    }
  }
}
for (const item of document.querySelectorAll('[data-settings]')) {
  item.onclick = () => openSetting(item.dataset.settings,item.dataset.target);
}
for (const item of document.querySelectorAll('[data-customers]')) {
  item.onclick = () => openCustomersByFilter(item.dataset.customers);
}
function reportGroup() {
  return $('#settings-groups > details[data-report][open]');
}
function reportVisible() {
  return ['overview','settings'].includes(document.body.dataset.view);
}
// A details toggle event can arrive after the next paint. Mount the selected
// report before that paint so a previous gateway list is never briefly shown.
const reportOpening = new MutationObserver(changes => {
  const group = changes.find(change => change.target.open)?.target;
  if (!group || document.body.dataset.view !== 'settings') return;
  group.querySelector('.compact-setting-body').prepend($('#report-toolbar'));
  if (!healthReport || Date.now() - healthLoadedAt > 60000) void loadHealth();
  else renderHealth();
});
for (const group of settingGroups) {
  if (group.hasAttribute('data-report')) reportOpening.observe(group, {attributeFilter:['open']});
  group.addEventListener('toggle', () => {
    if (!group.open) {
      if (group.id === 'telegram-backups') clearBackupSecrets();
      if (group.id === 'settings-network') deviceMeasurement?.abort('stopped');
      if (group.id === 'settings-advanced') $('#admin-password-form').reset();
      return;
    }
    // Older browsers ignore the shared name on <details>.
    for (const other of settingGroups) if (other !== group && other.open) other.open = false;
    if (group.id === 'settings-update') void loadIosRelay();
    const bounds = group.firstElementChild.getBoundingClientRect();
    if ((bounds.top < 0 || bounds.bottom > innerHeight) && !group.querySelector('.compact-setting-body:focus-within')) {
      group.scrollIntoView({block:'start'});
    }
  });
}
function settingStatus(id, value, tone = '') {
  healthText($('#'+id+' > summary .setting-status'), value, tone);
}
function observationDuration(seconds, exact = false) {
  if (seconds < 86400) return measuredDuration(Math.ceil(seconds/60)*60);
  const days = fill('daysHours',{days:Math.floor(seconds/86400),hours:Math.floor(seconds/3600)%24});
  return exact && seconds % 3600 ? days + ' ' + measuredDuration(seconds%3600) : days;
}
function renderReportSummary(data, current, now, stale) {
  const pending = data ? t(data.last_sample ? 'monitorStale':'monitorWaiting') : t(healthError || 'loading');
  const active = data?.alerts.filter(item => item.kind !== 'devices' && item.state !== 'reminder');
  const issues = new Set(active?.filter(item => item.domain).map(item => item.domain));
  const affected = data?.gateways.filter(row => issues.has(row.domain) || (!stale(row.at) && row.error)).length;
  const incomplete = data?.gateways.some(row => stale(row.at));
  const problemCount = !current || (incomplete && !affected) ? '—' : (incomplete ? '≥ ' : '') + healthValue(affected);
  healthText($('#overview-problems'),problemCount, current && affected ? 'warn' : '');
  healthText($('#overview-alerts'),current ? healthValue(active.length) : '—', current && active.length ? 'warn' : '');
  settingStatus('vpn-health', current ? t('monitorAlerts')+' · '+healthValue(active.length) : pending,
    !current || active.length ? 'warn' : '');
  const enabled = flag => typeof flag === 'boolean' ? t(flag ? 'monitorOn':'monitorOff') : '—';
  const notice = data?.delivery === 'failed' ? t('monitorFailed') : enabled(data?.enabled);
  settingStatus('settings-notify', 'Telegram · ' + notice, data?.delivery === 'failed' ? 'bad' : '');
  const mode = data?.slowdown?.mode;
  let speed = mode === 'alert' ? t(data.slowdown.notify ? 'slowdownAlerting':'monitorSpeedRequires')
    : mode === 'off' ? t('monitorOff') : '—';
  if (mode === 'observe' && healthStamp(data.slowdown.until)) {
    const left = data.slowdown.until - now;
    speed = left > 0 ? t('slowdownObserving')+' · '+observationDuration(left) : t('slowdownEnded');
  }
  settingStatus('settings-speed', speed, mode === 'observe' ? 'warn' : '');
  settingStatus('settings-advanced', t('activeRecovery')+' · VPN '+enabled(data?.recovery?.enabled)
    +' · Panel '+enabled(data?.panel_watch?.enabled));
}

// One existing hub report shared by overview and all settings categories. No probes.
const healthRefresh = $('#monitor-refresh');
const healthToggle = $('#monitor-toggle');
const healthTest = $('#monitor-test');
const healthAccounts = $('#monitor-accounts-toggle');
const healthDevices = $('#monitor-devices-toggle');
const healthSpeed = $('#monitor-speed-toggle');
const slowdownDuration = $('#slowdown-duration');
const slowdownUnit = $('#slowdown-unit');
const slowdownButtons = {observe:$('#slowdown-observe'), alert:$('#slowdown-alert'), off:$('#slowdown-off')};
const panelWatchToggle = $('#panel-watch-toggle');
const healthRecovery = $('#monitor-recovery-toggle');
const healthVerify = $('#monitor-verify');
let healthReport = null;
let healthError = '';
let healthPageSize = 6;
let healthLoadedAt = 0;
let healthExpiry;

const healthKinds = {node:'nodeTitle', node_sync:'nodeAccountSync', devices:'monitorDevicesAlerts', unclosed:'monitorUnclosed', expiring:'monitorExpiring', gateway:'monitorGateway', latency:'monitorLatency', certificate:'monitorCertificate', speed:'monitorSpeedDrop',
  slowdown:'slowdownSuspect', panel_sync:'panelSync', panel_web:'panelWeb',
  cpu:'cpuUsage', ram:'memoryUsage', queue:'monitorQueue', sessions:'monitorCapacity', service:'monitorService'};
const panelWebReasons = {ok:'testOk', timeout:'panelTimeout', refused:'panelRefused', http:'panelHTTP', tls:'panelTLS'};
const panelWebActions = {reloaded:'panelReloaded', failed:'panelFailed', deferred:'panelDeferred'};
const slowdownStates = {normal:'monitorLoadNormal', suspect:'slowdownSuspect', insufficient:'monitorLoadUnknown', unknown:'monitorWaiting'};
const slowdownColumns = {online:'online', active:'slowdownActive', eligible:'slowdownEligible', slow:'slowdownSlow',
  mbps:'slowdownMedian', baseline:'slowdownBaseline'};
const healthStates = {reminder:'monitorReminder', observed:'monitorObserved', open:'monitorOpen', resolved:'monitorResolved'};
const healthReasons = {...probeLabels, node_offline:'nodeOffline', node_vpn:'nodeVpn', node_syncing:'nodeSyncDelayed', node_certificate:'nodeCertificate', public_timeout:'probeTimeoutBadge', stale:'monitorStale'};
const healthDelivery = {pending:'monitorPending', ok:'monitorSent', failed:'monitorFailed'};
const healthRecoveryLabels = {pending:'monitorRecoverPending', restarted:'monitorRestarted',
  failed:'monitorRecoverFailed', blocked:'monitorBlocked'};
const healthStamp = epoch => Number.isSafeInteger(epoch) && epoch > 0 && epoch <= 253402300799;
const healthDate = epoch => healthStamp(epoch) ? dateText(epoch, {dateStyle:'short',timeStyle:'medium'}) : '—';
const healthValue = (x, unit = '') => Number.isFinite(x) && x >= 0 ? customerFormats().health.format(x) + unit : '—';

function healthMetrics(sample) {
  return [['CPU',healthValue(sample?.cpu,'%')], ['RAM',healthValue(sample?.ram,'%')],
    [t('monitorQueue'),healthValue(sample?.queue)],
    [t('monitorSessions'),healthValue(sample?.sessions) + ' / ' + healthValue(sample?.limit)],
    [t('monitorOther'),healthValue(sample?.other)]];
}
function healthText(node, text, tone = '') {
  if (node.textContent !== text) node.textContent = text;
  if (node.dataset.tone !== tone) node.dataset.tone = tone;
  return node;
}
function healthRow(parent, tag, text, tone) {
  return healthText(parent.appendChild(document.createElement(tag)), text, tone);
}
const dnsReasons = {not_found:'dnsMissing', temporary:'dnsTemporary', resolver:'dnsFailure', empty:'dnsEmpty',
  ipv4_mismatch:'dnsIPv4', ipv6:'dnsIPv6', multiple:'dnsMultiple'};
function healthDnsDetail(row, reason, detail) {
  if (reason === 'dns' && typeof detail === 'string' && Object.hasOwn(dnsReasons, detail)) {
    healthRow(row,'small',t(dnsReasons[detail]),'warn');
  }
}
function healthReason(row, reason, local, dns) {
  healthDnsDetail(row,reason,dns);
  if (reason) healthRow(row, 'span', t(Object.hasOwn(healthReasons, reason) ? healthReasons[reason] : 'probeNetwork'), 'bad');
  if (Object.hasOwn(localProbeLabels, local)) healthRow(row, 'small', t(localProbeLabels[local]));
}
function healthIncident(entry, warning = false) {
  const row = document.createElement('li');
  const kind = t(Object.hasOwn(healthKinds, entry.kind) ? healthKinds[entry.kind] : 'unknown');
  const tone = warning || entry.state === 'open' ? 'bad' : entry.state === 'resolved' ? 'good' : 'warn';
  const label = warning ? kind : t(Object.hasOwn(healthStates, entry.state) ? healthStates[entry.state] : 'unknown') + ' · ' + kind;
  const count = entry.kind === 'devices' ? entry.count : entry.accounts;
  healthRow(row, 'b', Number.isSafeInteger(count) ? label + ' · ' + count : label, tone);
  healthRow(row, 'time', healthDate(warning ? entry.since : entry.at));
  if (entry.domain) healthRow(row, 'strong', entry.domain);
  if (entry.kind === 'speed' && validHealthNumber(entry.tunnel_mbps) && validHealthNumber(entry.tunnel_baseline)
      && Number.isSafeInteger(entry.active_sessions) && entry.active_sessions > 0) {
    healthRow(row,'small',[t('slowdownTraffic'),healthNumber(entry.tunnel_baseline,'rx_mbps') + ' → ' +
      healthNumber(entry.tunnel_mbps,'rx_mbps'), fill('sessionsCount',{count:healthValue(entry.active_sessions)})].join(' · '));
  }
  if (entry.kind === 'slowdown') {
    const fields = Object.keys(slowdownColumns).filter(key => key !== 'online' && Number.isFinite(entry[key]));
    if (fields.length) healthRow(row, 'small', fields.map(key => t(slowdownColumns[key]) + ' ' + slowdownValue(entry,key)).join(' · '));
  } else if (entry.kind === 'panel_sync') {
    if (Number.isSafeInteger(entry.affected)) healthRow(row, 'small', t('monitorGateways') + ' · ' + healthValue(entry.affected));
    if (Array.isArray(entry.domains)) healthRow(row,'small',entry.domains.filter(d => typeof d === 'string').join(' · '));
  } else if (entry.kind === 'panel_web') {
    if (entry.reason) healthRow(row, 'small', t(Object.hasOwn(panelWebReasons, entry.reason) ? panelWebReasons[entry.reason] : 'unknown'));
  } else if (!warning && !['expiring','unclosed','devices'].includes(entry.kind)) {
    healthReason(row, entry.reason, entry.local, entry.dns_reason);
    const metrics = healthMetrics(entry).map(([name,value]) => name + ' ' + value);
    if (entry.kind === 'certificate' && healthStamp(entry.expires)) metrics.unshift(t('monitorValidUntil') + ' ' + healthDate(entry.expires));
    if (Number.isFinite(entry.ms)) metrics.unshift('TCP/TLS ' + healthValue(entry.ms, ' ms'));
    healthRow(row, 'small', metrics.join(' · '));
  }
  return row;
}

function slowdownValue(sample,key) {
  return key === 'mbps' || key === 'baseline' ? healthNumber(sample?.[key], 'rx_mbps') : healthValue(sample?.[key]);
}
function slowdownMinutes() {
  const amount = slowdownDuration.valueAsNumber;
  const unit = Number(slowdownUnit.value);
  if (![1,60,1440].includes(unit) || !/^[0-9]+$/.test(slowdownDuration.value) || !Number.isSafeInteger(amount)
      || amount < 1 || amount > 525600 / unit) return null;
  return amount * unit;
}
function validateSlowdown() {
  const invalid = slowdownMinutes() === null;
  const error = $('#slowdown-error');
  slowdownDuration.max = String(525600 / Number(slowdownUnit.value));
  slowdownDuration.setAttribute('aria-invalid', String(invalid));
  error.hidden = !invalid;
  error.textContent = invalid ? fill('slowdownInvalid', {max:slowdownDuration.max}) : '';
  slowdownButtons.observe.disabled = healthRefresh.disabled || invalid || !healthReport?.slowdown;
}
function renderSlowdownControls(data,busy) {
  const mode = data?.slowdown?.mode;
  const available = Object.hasOwn(slowdownButtons,mode);
  $('#monitor-slowdown').hidden = !available;
  slowdownDuration.disabled = slowdownUnit.disabled = busy || !available;
  if (!available) return;
  slowdownButtons.observe.textContent = t(mode === 'observe' ? 'slowdownRestart' : 'slowdownStart');
  slowdownButtons.alert.textContent = t(mode === 'observe' ? 'slowdownEarly' : 'slowdownNow');
  slowdownButtons.alert.hidden = mode === 'alert';
  slowdownButtons.alert.disabled = busy || mode === 'alert';
  slowdownButtons.off.hidden = mode === 'off';
  slowdownButtons.off.disabled = busy || mode === 'off';
  validateSlowdown();
}
function renderSlowdown(data,now,deadlines) {
  const s = data.slowdown;
  if (!Object.hasOwn(slowdownButtons,s?.mode)) return;
  const status = [t(s.mode === 'observe' ? 'slowdownObserving' : s.mode === 'alert' ? 'slowdownAlerting' : 'monitorOff')];
  if (s.mode === 'observe' && healthStamp(s.until)) {
    const left = s.until - now;
    if (left > 0) {
      status.push(t('remaining') + ' ' + observationDuration(left), t('slowdownUntil') + ' ' + healthDate(s.until));
      deadlines.push(now + (left % 60 || 60));
    } else status.push(t('slowdownEnded'));
  }
  if (s.mode === 'observe' && s.until > now) status.push(t('slowdownSilent'));
  if (s.mode === 'alert') status.push(s.notify === true ? 'Telegram · ' + t('monitorOn')
    : t(data.configured ? 'monitorSpeedRequires' : 'health_telegram_required'));
  healthText($('#slowdown-status'),status.join(' · '),s.mode === 'alert' && !s.notify ? 'warn' : '');
  const counts = $('#slowdown-counts');
  counts.hidden = s.mode === 'off';
  counts.textContent = fill('slowdownCounts',{windows:healthValue(s.windows), suspects:healthValue(s.suspects)});
  if (healthStamp(s.started_at)) counts.textContent += ' · ' + t('slowdownSince') + ' ' + healthDate(s.started_at);
  const table = $('#slowdown-table');
  table.hidden = s.mode === 'off' || !data.gateways.length;
  const rows = table.querySelector('tbody');
  rows.replaceChildren();
  if (table.hidden) return;
  for (const gateway of data.gateways) {
    const sample = gateway.slowdown;
    const fresh = healthStamp(sample?.at) && sample.at <= now && now - sample.at <= 60;
    if (fresh) deadlines.push(sample.at + 61);
    const current = fresh && Object.hasOwn(slowdownStates,sample.status) && sample.status !== 'unknown';
    const label = current ? slowdownStates[sample.status] : !fresh && sample?.at ? 'monitorStale' : 'monitorWaiting';
    const row = rows.insertRow();
    const head = healthRow(row,'th',gateway.domain || '—');
    head.scope = 'row';
    healthRow(head,'span',t(label),current && sample.status === 'normal' ? 'good' : 'warn');
    if (healthStamp(sample?.at)) healthRow(head,'time',healthDate(sample.at));
    for (const [key,name] of Object.entries(slowdownColumns)) {
      const cell = healthRow(row,'td',current ? slowdownValue(sample,key) : '—');
      cell.dataset.label = t(name);
    }
  }
}
// Load the selected tunnel only while the administrator is viewing its history.
// Replacing the report, closing the view or changing tunnel invalidates older replies.
const slowdownHistory = $('#slowdown-history');
const slowdownDomain = $('#slowdown-domain');
const sensitivityButton = $('#slowdown-change');
const slowdownHour = $('#slowdown-hour');
const slowdownGraph = $('#slowdown-graph');
let historyView = null;

function historyGateway(data) {
  return data?.gateways.find(g => g.domain === slowdownDomain.value);
}

function showSlowdownHistory(data,busy) {
  const available = data?.slowdown?.history === true && data.gateways.length > 0;
  slowdownHistory.hidden = !available;
  if (!available) {
    historyView = null;
    return;
  }
  slowdownDomain.disabled = busy;
  const gateway = historyGateway(data);
  sensitivityButton.disabled = busy || ![2,3].includes(gateway?.minimum);
  if (!slowdownHistory.open || !$('#settings-speed').open || busy) return;
  if (historyView?.report !== data) {
    const selected = slowdownDomain.value;
    slowdownDomain.replaceChildren(...data.gateways.map(g => new Option(g.domain,g.domain)));
    if (data.gateways.some(g => g.domain === selected)) slowdownDomain.value = selected;
  }
  const minimum = historyGateway(data)?.minimum;
  sensitivityButton.disabled = sensitivityButton.hidden = ![2,3].includes(minimum);
  sensitivityButton.textContent = t(minimum === 3 ? 'slowdownToSensitive' : 'slowdownToStandard');
  healthText($('#slowdown-threshold'), sensitivityButton.hidden ? t('monitorWaiting') :
    t(minimum === 3 ? 'slowdownStandard' : 'slowdownSensitive'));
  if (historyView?.report !== data || historyView.domain !== slowdownDomain.value) {
    void fetchSlowdownHistory(data,[]);
  } else renderHistoryPage(historyView);
}

async function fetchSlowdownHistory(report, cursors) {
  const domain = slowdownDomain.value;
  const view = historyView = {domain,report,cursors};
  renderHistoryPage(view);
  const before = cursors.at(-1);
  const suffix = before ? '&before=' + before : '';
  try {
    const data = await api('/api/diagnostics/health/slowdown-history?domain=' + encodeURIComponent(domain) + suffix);
    if (!healthStamp(data?.now) || data.domain !== domain || !Array.isArray(data.hours)
        || data.hours.length !== 24 || !Array.isArray(data.suspects) || data.suspects.length > 30
        || !Number.isSafeInteger(data.total) || data.total < data.suspects.length
        || (data.next_before != null && (!healthStamp(data.next_before) || data.next_before >= (before || data.now+1)))) {
      throw new Error();
    }
    view.data = data;
  } catch {
    view.failed = true;
  }
  if (view === historyView && report === healthReport && slowdownHistory.open && $('#settings-speed').open) {
    if (!before) slowdownHour.value = '23';
    renderHistoryPage(view);
  }
}

function renderHistoryPage(view) {
  const data = view.data;
  const status = $('#slowdown-history-status');
  status.hidden = Boolean(data);
  $('#slowdown-history-data').hidden = !data;
  if (!data) {
    healthText(status,t(view.failed ? 'health_unavailable' : 'loading'),view.failed ? 'bad' : '');
    return;
  }
  renderSlowdownChart(data);
  const list = $('#slowdown-log');
  list.replaceChildren();
  const validCount = n => Number.isSafeInteger(n) && n >= 0;
  for (const sample of data.suspects) {
    if (!healthStamp(sample?.at) || sample.at > data.now || sample.at <= data.now - 86400
        || ![sample.active,sample.eligible,sample.slow].every(validCount)
        || ![2,3].includes(sample.minimum) || sample.eligible < sample.minimum || sample.active < sample.eligible
        || sample.slow > sample.eligible || !validHealthNumber(sample.mbps) || !validHealthNumber(sample.baseline)) continue;
    const row = list.appendChild(document.createElement('li'));
    healthRow(row,'time',healthDate(sample.at));
    healthRow(row,'strong',slowdownValue(sample,'baseline') + ' → ' + slowdownValue(sample,'mbps'),'warn');
    healthRow(row,'small',['active','eligible','slow'].map(k => t(slowdownColumns[k]) + ' ' + healthValue(sample[k])).join(' · ')
      + ' · ' + t(sample.minimum === 2 ? 'slowdownSensitive' : 'slowdownStandard'));
  }
  list.scrollTop = 0;
  healthText($('#slowdown-total'),healthValue(data.total),data.total > 0 ? 'warn' : '');
  $('#slowdown-pages').hidden = !view.cursors.length && !data.next_before;
  $('#slowdown-newer').disabled = !view.cursors.length;
  $('#slowdown-older').disabled = !data.next_before;
}

function renderSlowdownChart(data) {
  const start = data.now - 86400;
  const samples = data.hours.map((sample,i) =>
    sample?.at === start + i*3600 && validHealthNumber(sample.mbps) && sample.count > 0 ? sample : null);
  const empty = !samples.some(Boolean);
  $('#slowdown-plot').hidden = empty;
  $('#slowdown-no-data').hidden = !empty;
  if (empty) return;
  const peak = Math.max(...samples.map(s => s?.mbps || 0));
  const bars = [], flags = [];
  samples.forEach((s,i) => {
    if (!s) return;
    const group = s.suspects > 0 ? flags : bars;
    group.push('M' + (i*10 + 5) + ' 78v-' + Math.max(2, s.mbps/(peak || 1) * 76).toFixed(2));
  });
  $('#slowdown-bars').setAttribute('d',bars.join(''));
  $('#slowdown-flags').setAttribute('d',flags.join(''));
  healthText($('#slowdown-peak'),t('monitorPeak') + ' · ' + healthNumber(peak,'rx_mbps'));
  const time = stamp => dateText(stamp,{hour:'2-digit',minute:'2-digit'});
  const dates = $('#slowdown-times');
  dates.replaceChildren();
  for (const i of [0,12,24]) healthRow(dates,'small',time(start+i*3600));
  slowdownHour.oninput = () => {
    const i = slowdownHour.valueAsNumber, sample = samples[i], at = start + i*3600;
    const span = dateText(at,{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}) + ' – ' + time(at+3600);
    const value = span + ' · ' + (sample ? slowdownValue(sample,'mbps') : t('monitorGap'));
    const counts = sample ? fill('slowdownHourCounts',{count:healthValue(sample.count),
      eligible:healthValue(sample.eligible_count),suspects:healthValue(sample.suspects)}) : '';
    healthText($('#slowdown-hour-value'), value);
    healthText($('#slowdown-hour-counts'), counts, sample?.suspects > 0 ? 'warn' : '');
    slowdownHour.setAttribute('aria-valuetext', value + ' ' + counts);
    $('#slowdown-cursor').setAttribute('d','M' + (i*10 + 5) + ' 0V80');
  };
  slowdownHour.oninput();
}
slowdownGraph.onclick = e => {
  const box = slowdownGraph.getBoundingClientRect();
  slowdownHour.value = Math.floor(24 * (e.clientX - box.left) / box.width);
  slowdownHour.oninput();
};
slowdownDomain.onchange = () => showSlowdownHistory(healthReport,healthRefresh.disabled);
slowdownHistory.ontoggle = () => {
  if (slowdownHistory.open) showSlowdownHistory(healthReport,healthRefresh.disabled);
  else historyView = null;
};
function nextHistoryPage(older) {
  if (!historyView?.data || healthRefresh.disabled || historyView.report !== healthReport) return;
  const {cursors,data} = historyView;
  if (older ? data.next_before : cursors.length) {
    void fetchSlowdownHistory(healthReport,older ? [...cursors,data.next_before] : cursors.slice(0,-1));
  }
}
$('#slowdown-newer').onclick = () => nextHistoryPage(false);
$('#slowdown-older').onclick = () => nextHistoryPage(true);
sensitivityButton.onclick = () => loadHealth('sensitivity');

function renderPanelWatch(watch,busy) {
  const available = typeof watch?.enabled === 'boolean';
  $('#monitor-panel-watch').hidden = !available;
  panelWatchToggle.disabled = busy || !available;
  if (!available) return;
  const state = [t(watch.enabled ? 'monitorOn' : 'monitorOff')];
  if (healthStamp(watch.at)) {
    state.push(t(Object.hasOwn(panelWebReasons,watch.status) ? panelWebReasons[watch.status] : 'unknown'),healthDate(watch.at));
  }
  if (Object.hasOwn(panelWebActions,watch.action)) state.push(t(panelWebActions[watch.action]),healthDate(watch.action_at));
  healthText($('#panel-watch-status'),state.join(' · '),watch.action === 'failed' ? 'bad' : '');
  panelWatchToggle.textContent = t(watch.enabled ? 'panelWatchOff' : 'panelWatchOn');
}

function renderHealthActions(data) {
  const busy = healthRefresh.disabled;
  const recovery = data?.recovery;
  renderSlowdownControls(data,busy);
  showSlowdownHistory(data,busy);
  renderPanelWatch(data?.panel_watch,busy);
  healthToggle.disabled = busy || !data || (!data.enabled && !data.configured);
  healthTest.disabled = busy || !data?.enabled || !data?.configured;
  const accountsAvailable = typeof data?.accounts_enabled === 'boolean';
  $('#monitor-accounts').hidden = !accountsAvailable;
  healthAccounts.disabled = busy || !accountsAvailable || !data.enabled || !data.configured;
  if (accountsAvailable) {
    healthAccounts.textContent = t(data.accounts_enabled ? 'monitorAccountsOff' : 'monitorAccountsOn');
    const status = data.enabled && data.configured ? (data.accounts_enabled ? 'monitorOn' : 'monitorOff') : 'monitorSpeedRequires';
    healthText($('#monitor-accounts-status'), t(status));
  }
  const devicesAvailable = typeof data?.devices_enabled === 'boolean';
  $('#monitor-devices').hidden = !devicesAvailable;
  healthDevices.disabled = busy || !devicesAvailable || !data.enabled || !data.configured;
  if (devicesAvailable) {
    healthDevices.textContent = t(data.devices_enabled ? 'monitorDevicesOff' : 'monitorDevicesOn');
    const status = data.enabled && data.configured ? (data.devices_enabled ? 'monitorOn' : 'monitorOff') : 'monitorSpeedRequires';
    healthText($('#monitor-devices-status'), t(status));
  }
  const speedAvailable = typeof data?.speed_enabled === 'boolean';
  $('#monitor-speed').hidden = !speedAvailable;
  healthSpeed.disabled = busy || !speedAvailable || !data.enabled || !data.configured;
  if (speedAvailable) {
    healthSpeed.textContent = t(data.speed_enabled ? 'monitorSpeedOff' : 'monitorSpeedOn');
    const status = data.enabled && data.configured ? (data.speed_enabled ? 'monitorOn' : 'monitorOff') : 'monitorSpeedRequires';
    healthText($('#monitor-speed-status'), t(status));
  }
  healthRecovery.disabled = busy || typeof recovery?.enabled !== 'boolean';
  healthVerify.disabled = busy || data?.standby?.encrypted !== true;
  $('#monitor-recovery').hidden = typeof recovery?.enabled !== 'boolean';
  if (!data) return;
  const note = [t(data.enabled ? 'monitorOn' : 'monitorOff')];
  if (!data.configured) note.push(t('health_telegram_required'));
  else if (data.enabled && Object.hasOwn(healthDelivery, data.delivery)) note.push(t(healthDelivery[data.delivery]));
  healthText($('#monitor-delivery'), note.join(' · '), data.enabled && data.delivery === 'failed' ? 'bad' : '');
  healthToggle.textContent = t(data.enabled ? 'monitorDisable' : 'monitorEnable');
  const test = $('#monitor-test-status');
  test.hidden = !healthStamp(data.test?.at) || typeof data.test.ok !== 'boolean';
  if (!test.hidden) {
    healthText(test, t(data.test.ok ? 'monitorTestOk' : 'monitorTestFailed') + ' · ' + healthDate(data.test.at),
      data.test.ok ? 'good' : 'bad');
  }
  if (typeof recovery?.enabled === 'boolean') {
    const state = [t(recovery.enabled ? 'monitorOn' : 'monitorOff')];
    if (Object.hasOwn(healthRecoveryLabels, recovery.status)) {
      state.push(t(healthRecoveryLabels[recovery.status]), healthDate(recovery.at));
    }
    healthText($('#monitor-recovery-status'), state.join(' · '), recovery.status === 'failed' ? 'bad' : '');
    healthRecovery.textContent = t(recovery.enabled ? 'monitorRecoveryOff' : 'monitorRecoveryOn');
  }
  const standby = data.standby;
  $('#monitor-standby').hidden = typeof standby?.armed !== 'boolean';
  if (typeof standby?.armed !== 'boolean') return;
  healthText($('#monitor-standby-status'), t(standby.armed ? 'monitorArmed' : 'monitorUnarmed'));
  const last = healthStamp(standby.last_backup_at) ? healthDate(standby.last_backup_at) : t('backupNoneSent');
  const schedule = [5,10,24].includes(standby.interval_hours) ? t('backup' + standby.interval_hours + 'h') : t('backupOff');
  const ready = standby.encrypted === true && data.configured;
  const backup = ready ? [t('backupLastSuccess'), last, t('backupIntervalLabel'), schedule].join(' · ')
    : t(data.configured ? 'backupKeyNeeded' : 'health_telegram_required');
  healthText($('#monitor-standby-backup'), backup, ready && healthStamp(standby.last_backup_at) ? '' : 'warn');
  const result = $('#monitor-verify-status');
  const verify = standby.verify;
  $('#monitor-verify-note').hidden = standby.encrypted !== true;
  result.hidden = !healthStamp(verify?.at) || typeof verify.ok !== 'boolean';
  if (!result.hidden) {
    const text = [t(verify.ok ? 'monitorVerifyOk' : 'monitorVerifyFailed'), healthDate(verify.at)];
    if (verify.automatic === true) text.unshift(t('backupAutoKind'));
    if (standby.armed && healthStamp(verify.created_at)) {
      text.push(t(verify.ok ? 'monitorCreated' : 'monitorPreviousCopy') + ' ' + healthDate(verify.created_at));
    }
    healthText(result, text.join(' · '), verify.ok ? 'good' : 'bad');
  }
}

function renderHealthCapacity(data, current) {
  const capacity = data.capacity;
  const outlook = $('#monitor-outlook');
  outlook.hidden = !capacity || typeof capacity !== 'object';
  if (outlook.hidden) return;
  const levels = {normal:'monitorLoadNormal', busy:'monitorLoadBusy', critical:'monitorLoadCritical'};
  const limit = data.metrics?.limit;
  const known = current && Number.isSafeInteger(limit) && limit > 0
    && Number.isSafeInteger(capacity.remaining) && capacity.remaining >= 0 && capacity.remaining <= limit;
  const level = known && typeof capacity.level === 'string' && Object.hasOwn(levels,capacity.level) ? capacity.level : 'unknown';
  const tone = {normal:'good',busy:'warn',critical:'bad'}[level] || '';
  const bar = $('#monitor-load-bar');
  bar.hidden = !known;
  bar.dataset.tone = tone;
  if (known) bar.value = 100 * (limit - capacity.remaining) / limit;
  const text = t(!current ? 'monitorStale' : levels[level] || 'monitorLoadUnknown');
  healthText($('#monitor-load'), known ? text + ' · ' + t('monitorOccupied') + ' ' + healthValue(bar.value,'%') : text, tone);
  const forecast = $('#monitor-forecast');
  forecast.replaceChildren();
  const facts = forecast.appendChild(document.createElement('dl'));
  for (const [label, value] of [['monitorFree',known ? capacity.remaining : null], ['monitorPeakDay',capacity.peak_24h],
      ['monitorEstimate',current ? capacity.predicted_30m : null], ['monitorSamples',capacity.samples]]) {
    const pair = facts.appendChild(document.createElement('div'));
    healthRow(pair,'dt',t(label));
    healthRow(pair,'dd',Number.isSafeInteger(value) ? healthValue(value) : '—');
  }
  healthRow(forecast,'small', t('monitorCapacityHint'));
}

const delayLabels = {retry:'monitorDelayRetry', queue:'monitorDelayQueue', capacity:'monitorDelayCapacity',
  load:'monitorDelayLoad', local_tls:'monitorDelayLocal', external:'monitorDelayExternal',
  certificate:'monitorDelayCert', dns:'monitorDelayDns', wireguard:'monitorDelayWg', loss:'monitorDelayLoss',
  multiple:'monitorDelayMultiple'};
function renderHealthDelay(row, delay) {
  if (!delay || typeof delay !== 'object') return;
  healthRow(row,'small', t('monitorTlsPeak') + ' · ' + healthValue(delay.peak_ms, ' ms'));
  if (!Number.isSafeInteger(delay.slow_count) || delay.slow_count < 1) return;
  const detail = healthRow(row, 'div', '');
  detail.className = 'monitor-delay';
  healthRow(detail,'b', t('monitorSlowCount') + ' · ' + healthValue(delay.slow_count), 'warn');
  healthRow(detail,'small', t('monitorLastDelay') + ' · ' + healthDate(delay.last_at));
  const cause = typeof delay.reason === 'string' && Object.hasOwn(delayLabels, delay.reason)
    ? (delay.reason === 'multiple' ? '' : t('monitorPossible') + ' · ') + t(delayLabels[delay.reason]) : t('monitorDelayUnknown');
  healthRow(detail,'small', cause);
  healthDnsDetail(detail,delay.reason,delay.dns_reason);
}

function gatewayGB(amount) {
  if (!Number.isFinite(amount) || amount < 0) return '—';
  const gb = amount > 0 && amount < 1e7 ? '<' + customerFormats().decimal.format(.01)
    : customerFormats().decimal.format(amount / 1e9);
  return gb + ' GB';
}

function renderHealthVolume(row, traffic) {
  if (!traffic || typeof traffic !== 'object') return;
  const totals = row.appendChild(document.createElement('dl'));
  totals.className = 'monitor-volume';
  for (const [key,label] of [['day','monitorToday'],['month','monitorMonth']]) {
    const amount = traffic[key + '_bytes'];
    const seconds = traffic[key + '_seconds'];
    const known = Number.isFinite(amount) && amount >= 0 && Number.isSafeInteger(seconds) && seconds > 0;
    const item = totals.appendChild(document.createElement('div'));
    healthRow(item, 'dt', t(label) + ' · UTC');
    if (!known) { healthRow(item, 'dd', '—'); continue; }
    healthRow(item, 'dd', gatewayGB(amount));
    const coverage = item.appendChild(document.createElement('dd'));
    healthRow(coverage, 'small', t('monitorMeasured') + ' · ' + measuredDuration(seconds));
  }
}

function validHealthNumber(value, metric) {
  return Number.isFinite(value) && value >= 0 && (metric !== 'loss_pct' || value <= 100);
}
function healthNumber(value, metric) {
  if (!validHealthNumber(value, metric)) return '—';
  if (metric === 'rx_mbps' || metric === 'tx_mbps') {
    return speedText(value, new Intl.NumberFormat(locale(), {maximumFractionDigits:2}));
  }
  return healthValue(value, metric === 'loss_pct' ? '%' : metric === 'ms' ? ' ms' : '');
}
function renderHealthTraffic(row, gateway, stale) {
  if (!('rate_at' in gateway || 'loss_at' in gateway)) return;
  const traffic = healthRow(row, 'div', '');
  traffic.className = 'monitor-traffic';
  const rates = ['rx_mbps','tx_mbps'].map(key => stale(gateway.rate_at) ? '—' : healthNumber(gateway[key], key));
  const speed = healthRow(traffic, 'b', '↓ ' + rates[0] + ' · ↑ ' + rates[1]);
  speed.setAttribute('aria-label', t('speedDownload') + ' ' + rates[0] + ', ' + t('speedUpload') + ' ' + rates[1]);
  const loss = stale(gateway.loss_at) ? null : gateway.loss_pct;
  healthRow(traffic, 'small', t('qualityLoss') + ' ' + healthNumber(loss, 'loss_pct'),
    validHealthNumber(loss, 'loss_pct') && loss > 0 ? 'warn' : '');
  const stamps = [gateway.rate_at,gateway.loss_at].filter(healthStamp);
  if (stamps.some(stale)) healthRow(traffic, 'small', t('monitorStale'), 'warn');
}

// Missing hours stay empty. A measured zero has its own small tick on the baseline.
const monitorDomain = $('#monitor-domain');
const monitorMetric = $('#monitor-metric');
const monitorHour = $('#monitor-hour');
const monitorGraph = $('#monitor-graph');
function renderHealthChart(data) {
  const gateways = data.gateways.filter(g => typeof g.domain === 'string' && Array.isArray(g.history));
  $('#monitor-chart').hidden = !gateways.length;
  if (!gateways.length) return;
  const selected = monitorDomain.value;
  monitorDomain.replaceChildren(...gateways.map(g => new Option(g.domain, g.domain)));
  if (gateways.some(g => g.domain === selected)) monitorDomain.value = selected;
  const key = monitorMetric.value;
  const start = (Math.floor(data.now / 3600) - 167) * 3600;
  const samples = Array(168).fill(null);
  for (const point of gateways[monitorDomain.selectedIndex].history) {
    if (!healthStamp(point?.at) || !validHealthNumber(point[key], key)) continue;
    // WireGuard samples can exist before the first TCP/TLS check of the hour.
    if (key === 'failures' && !(point.checks > 0)) continue;
    const index = (point.at - start) / 3600;
    if (Number.isInteger(index) && index >= 0 && index < samples.length) samples[index] = point[key];
  }
  const empty = samples.every(value => value === null);
  $('#monitor-plot').hidden = empty;
  $('#monitor-empty').hidden = !empty;
  if (empty) return;
  const peak = Math.max(...samples);
  const scale = peak || 1;
  const bars = samples.map((value, i) => value === null ? '' :
    'M' + (i*5 + 2.5) + ' 110v-' + Math.max(2, value/scale * 108).toFixed(2));
  $('#monitor-bars').setAttribute('d', bars.join(''));
  healthText($('#monitor-peak'), t('monitorPeak') + ' · ' + healthNumber(peak, key));
  const dates = $('#monitor-dates');
  dates.replaceChildren();
  for (const index of [0, 84, 167]) {
    healthRow(dates, 'small', dateText(start + index*3600, {day:'numeric', month:'short'}));
  }
  monitorHour.oninput = () => {
    const i = monitorHour.valueAsNumber;
    const stamp = dateText(start + i*3600, {day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
    const value = samples[i] === null ? t('monitorGap') : healthNumber(samples[i], key);
    healthText($('#monitor-value'), stamp + ' · ' + value);
    monitorHour.setAttribute('aria-valuetext', stamp + ' · ' + value);
    $('#monitor-cursor').setAttribute('d', 'M' + (i*5 + 2.5) + ' 0V112');
  };
  monitorHour.oninput();
}
monitorGraph.onclick = event => {
  const box = monitorGraph.getBoundingClientRect();
  monitorHour.value = Math.floor(168 * (event.clientX - box.left) / box.width);
  monitorHour.oninput();
};
monitorDomain.onchange = monitorMetric.onchange = () => { if (healthReport) renderHealthChart(healthReport); };

function renderHealth() {
  clearTimeout(healthExpiry);
  const data = healthReport;
  const status = $('#monitor-status');
  $('#monitor-data').hidden = !data;
  renderHealthActions(data);
  if (!data) renderReportSummary(null,false);
  if (!data) return healthText(status, t(healthError || 'loading'), healthError ? 'bad' : '');

  // Use the server clock even when the administrator's device clock is skewed.
  const now = data.now + Math.floor((Date.now() - healthLoadedAt) / 1000);
  const stale = epoch => !healthStamp(epoch) || epoch > now || now - epoch > 180;
  const current = !stale(data.last_sample);
  renderReportSummary(data,current,now,stale);
  const label = data.last_sample ? t(current ? 'monitorLatest' : 'monitorStale') + ' · ' + healthDate(data.last_sample) : t('monitorWaiting');
  healthText(status, label, current ? '' : 'warn');
  const deadlines = [data.last_sample, ...data.gateways.flatMap(item => [item.at,item.rate_at,item.loss_at])]
    .filter(epoch => !stale(epoch)).map(epoch => epoch + 181);
  // Overview and collapsed settings only display the summaries. The report
  // toggle paints the complete, current snapshot when a section is opened.
  const detailed = document.body.dataset.view === 'settings' && reportGroup();
  if (detailed) renderSlowdown(data,now,deadlines);
  else if (data.slowdown?.mode === 'observe' && healthStamp(data.slowdown.until) && data.slowdown.until > now) {
    deadlines.push(now + ((data.slowdown.until - now) % 60 || 60));
  }
  if (reportVisible() && deadlines.length) {
    healthExpiry = setTimeout(renderHealth, (Math.min(...deadlines) - now) * 1000);
  }
  if (!detailed) return;

  const metrics = $('#monitor-metrics');
  metrics.replaceChildren();
  for (const [name,value] of healthMetrics(data.metrics)) {
    const pair = metrics.appendChild(document.createElement('div'));
    healthRow(pair, 'dt', name);
    healthRow(pair, 'dd', value);
  }
  renderHealthCapacity(data,current);
  const openAlerts = data.alerts.filter(item => item.kind !== 'devices' && item.state !== 'reminder');
  $('#monitor-alerts').hidden = !openAlerts.length;
  $('#monitor-warnings').replaceChildren(...openAlerts.map(item => healthIncident(item, true)));
  const gateways = $('#monitor-gateways');
  gateways.replaceChildren();
  $('#monitor-volume-hint').hidden = !data.gateways.some(g => g.traffic);
  if (!data.gateways.length) healthRow(gateways, 'li', t('monitorWaiting'));
  for (const gateway of data.gateways) {
    const row = gateways.appendChild(document.createElement('li'));
    healthRow(row, 'strong', gateway.domain || '—');
    healthRow(row, 'time', healthDate(gateway.at));
    if (!gateway.at) healthRow(row, 'span', t('monitorWaiting'), 'warn');
    else if (!current || stale(gateway.at)) healthRow(row, 'span', t('monitorStale'), 'warn');
    else if (gateway.error === null && Number.isFinite(gateway.ms) && gateway.checks > 0) {
      healthRow(row, 'span', 'TCP/TLS · ' + t('testOk'), gateway.attempts > 1 || gateway.ms >= 2000 ? 'warn' : 'good');
    }
    healthReason(row, gateway.error, gateway.local, gateway.dns_reason);
    healthRow(row, 'b', [healthValue(gateway.ms, ' ms'), t('monitorAttempts') + ' ' + healthValue(gateway.attempts)].join(' · '));
    healthRow(row, 'small', t('monitorChecks') + ' ' + healthValue(gateway.checks) + ' · ' + t('monitorFailures') + ' ' + healthValue(gateway.failures));
    renderHealthDelay(row,gateway.delay);
    const remaining = healthStamp(gateway.expires) ? gateway.expires - now : Infinity;
    healthRow(row, 'small', t('monitorValidUntil') + ' · ' + healthDate(gateway.expires),
      remaining <= 0 ? 'bad' : remaining <= 14 * 86400 ? 'warn' : '');
    renderHealthTraffic(row, gateway, epoch => !current || stale(epoch));
    renderHealthVolume(row,gateway.traffic);
  }
  renderHealthChart(data);
  const events = $('#monitor-events');
  events.replaceChildren(...data.events.slice(0, healthPageSize).map(item => healthIncident(item)));
  if (!data.events.length) healthRow(events, 'li', t(data.last_sample ? 'monitorNoEvents' : 'monitorWaiting'));
  $('#monitor-more').hidden = data.events.length <= healthPageSize;
}

function healthAction(action,mode) {
  if (!healthReport) return null;
  if (action === 'slowdown' && healthReport.slowdown && Object.hasOwn(slowdownButtons,mode)) {
    const observing = healthReport.slowdown.mode === 'observe';
    const title = {observe:observing ? 'slowdownRestart' : 'slowdownStart',
      alert:observing ? 'slowdownEarly' : 'slowdownNow', off:'slowdownOff'}[mode];
    const body = {mode};
    let message = t(mode === 'off' ? 'slowdownStop' : 'slowdownPrivacy');
    if (mode === 'observe') {
      body.minutes = slowdownMinutes();
      if (!body.minutes) return null;
      message = fill('slowdownConfirm',{duration:observationDuration(body.minutes * 60,true)}) + ' ' + message;
    }
    return {button:slowdownButtons[mode],title,message,body,valid:data => data.slowdown?.mode === mode
      && (mode !== 'observe' || (data.slowdown.minutes === body.minutes && healthStamp(data.slowdown.until)))};
  }
  if (action === 'sensitivity' && healthReport.slowdown?.history === true && slowdownHistory.open) {
    const gateway = historyGateway(healthReport);
    if (![2,3].includes(gateway?.minimum)) return null;
    const domain = gateway.domain, minimum = gateway.minimum === 3 ? 2 : 3;
    const title = minimum === 2 ? 'slowdownToSensitive' : 'slowdownToStandard';
    const message = [domain,t(minimum === 2 ? 'slowdownSensitivityHint' : 'slowdownStandard'),t('slowdownSensitivityKeep')].join(' · ');
    return {button:sensitivityButton,title,message,body:{domain,minimum},
      valid:data => data.gateways.some(g => g.domain === domain && g.minimum === minimum)};
  }
  if (action === 'panel-watch' && typeof healthReport.panel_watch?.enabled === 'boolean') {
    const enabled = !healthReport.panel_watch.enabled;
    return {button:panelWatchToggle, title:enabled ? 'panelWatchOn' : 'panelWatchOff', danger:enabled,
      message:t(enabled ? 'panelWatchHint' : 'panelWatchStop'),body:{enabled},valid:data => data.panel_watch?.enabled === enabled};
  }
  if (action === 'telegram') {
    const enabled = !healthReport.enabled;
    const reset = (!enabled && healthReport.speed_enabled === true ? ' ' + t('monitorSpeedReset') : '')
      + (!enabled && ['alert','observe'].includes(healthReport.slowdown?.mode) ? ' ' + t('slowdownReset') : '')
      + (!enabled && healthReport.devices_enabled === true ? ' ' + t('monitorDevicesStop') : '')
      + (!enabled && healthReport.accounts_enabled === true ? ' ' + t('monitorAccountsReset') : '');
    return {button:healthToggle, title:enabled ? 'monitorEnable' : 'monitorDisable',
      message:t(enabled ? 'monitorConfirm' : 'monitorStop') + reset, body:{enabled}, valid:data => data.enabled === enabled};
  }
  if (action === 'devices') {
    const enabled = !healthReport.devices_enabled;
    return {button:healthDevices, title:enabled ? 'monitorDevicesOn' : 'monitorDevicesOff',
      message:t(enabled ? 'monitorDevicesHint' : 'monitorDevicesStop'), body:{enabled}, valid:data => data.devices_enabled === enabled};
  }
  if (action === 'accounts') {
    const enabled = !healthReport.accounts_enabled;
    return {button:healthAccounts, title:enabled ? 'monitorAccountsOn' : 'monitorAccountsOff',
      message:t(enabled ? 'monitorAccountsHint' : 'monitorAccountsStop'), body:{enabled}, valid:data => data.accounts_enabled === enabled};
  }
  if (action === 'speed') {
    const enabled = !healthReport.speed_enabled;
    return {button:healthSpeed, title:enabled ? 'monitorSpeedOn' : 'monitorSpeedOff',
      message:t(enabled ? 'monitorSpeedConfirm' : 'monitorSpeedStop'), body:{enabled}, valid:data => data.speed_enabled === enabled};
  }
  if (action === 'recovery') {
    const enabled = !healthReport.recovery?.enabled;
    return {button:healthRecovery, title:enabled ? 'monitorRecoveryOn' : 'monitorRecoveryOff', danger:enabled,
      message:enabled ? t('monitorRecoveryHint') + ' ' + t('monitorRecoveryLimit') : t('monitorRecoveryStop'),
      body:{enabled}, valid:data => data.recovery?.enabled === enabled};
  }
  if (action === 'telegram-test') {
    return {button:healthTest, title:'monitorTest', message:t('monitorTestConfirm'), body:{confirm:'send_test'},
      valid:data => healthStamp(data.test?.at) && typeof data.test.ok === 'boolean'};
  }
  if (action === 'verify-backup') {
    return {button:healthVerify, title:'monitorVerify', message:t('monitorVerifyConfirm'), body:{confirm:'verify_backup'},
      valid:data => healthStamp(data.standby?.verify?.at) && typeof data.standby.verify.ok === 'boolean'};
  }
  return null;
}

// Auto-refresh the existing measurements only while an operator is using
// them. Keep the last snapshot on screen until its own freshness limits pass.
// A manual action always wins a race against a pending background GET.
let healthPolling = null;
let healthRetryAfter = 0;
function validHealthSnapshot(data) {
  return healthStamp(data?.now) && typeof data.enabled === 'boolean' && typeof data.configured === 'boolean' &&
    [data.gateways, data.alerts, data.events].every(rows => Array.isArray(rows) &&
      rows.every(item => item && typeof item === 'object'));
}
function healthPollContext() {
  if (document.hidden || healthRefresh.disabled || document.querySelector('dialog[open]')) return null;
  if (document.body.dataset.view === 'overview') return 'overview';
  if (document.body.dataset.view !== 'settings') return null;
  const id = reportGroup()?.id;
  if (id === 'vpn-health' || (id === 'settings-speed' && !slowdownHistory.open)) return id;
  return null;
}
async function refreshVisibleHealth() {
  const view = healthPollContext();
  if (!view || healthPolling || Date.now() < healthRetryAfter) return;
  const before = healthReport;
  const interval = view === 'settings-speed' ? 30000 : 60000;
  if (before && Date.now() - healthLoadedAt < interval) return;
  if (!before) {
    // Following an initial error reuse the normal loader and form defaults.
    healthRetryAfter = Date.now() + 60000;
    return loadHealth();
  }
  const controller = healthPolling = new AbortController();
  const timer = setTimeout(() => controller.abort(), 12000);
  try {
    const data = await api('/api/diagnostics/health', 'GET', undefined, {signal:controller.signal});
    if (controller.signal.aborted || before !== healthReport || view !== healthPollContext()) return;
    if (!validHealthSnapshot(data)) throw new Error();
    healthLoadedAt = Date.now();
    healthRetryAfter = 0;
    healthReport = data;
    renderHealth();
  } catch {
    // Report expiry is driven by the previous server sample, not the failed fetch.
    if (healthPolling === controller) healthRetryAfter = Date.now() + 60000;
  } finally {
    clearTimeout(timer);
    if (healthPolling === controller) healthPolling = null;
  }
}
setInterval(refreshVisibleHealth, 15000);
document.addEventListener('visibilitychange', refreshVisibleHealth);

async function loadHealth(action = '',mode) {
  if (healthRefresh.disabled || !reportVisible()) return;
  const group = reportGroup();
  const change = healthAction(action,mode);
  if (action && (!change || change.button.disabled || !group?.contains(change.button) || document.body.dataset.view !== 'settings')) return;
  healthPolling?.abort();
  healthPolling = null;
  setBusy(healthRefresh, true);
  renderHealthActions(healthReport);
  try {
    if (change) {
      const {title, message, danger} = change;
      if (!await askAction({title, message, danger, confirmLabel:title})) return;
      if (group !== reportGroup() || document.body.dataset.view !== 'settings') return;
      setBusy(change.button, true);
    } else {
      healthReport = null;
      healthError = '';
      renderHealth();
    }
    const data = change ? await api('/api/diagnostics/health/' + action, 'POST', change.body)
      : await api('/api/diagnostics/health');
    if (!validHealthSnapshot(data) || (change && !change.valid(data))) throw new Error();
    healthRetryAfter = 0;
    healthError = '';
    healthPageSize = 6;
    healthLoadedAt = Date.now();
    healthReport = data;
    if ((!change || action === 'slowdown') && data.slowdown) {
      const minutes = data.slowdown.minutes;
      const total = Number.isSafeInteger(minutes) && minutes > 0 && minutes <= 525600 ? minutes : 1440;
      const unit = total > 1440 && total % 1440 === 0 ? 1440 : total % 60 === 0 ? 60 : 1;
      slowdownDuration.value = String(total / unit);
      slowdownUnit.value = String(unit);
    }
  } catch (error) {
    if (error.code === 'health_cooldown' && change) return toast(t(error.code), true);
    healthReport = null;
    healthRetryAfter = Date.now() + 60000;
    healthError = ['health_invalid','health_telegram_required'].includes(error.code) ? error.code : 'health_unavailable';
  } finally {
    setBusy(healthRefresh, false);
    if (change) setBusy(change.button, false);
    renderHealth();
  }
}
healthRefresh.onclick = () => loadHealth();
healthToggle.onclick = () => loadHealth('telegram');
healthTest.onclick = () => loadHealth('telegram-test');
healthAccounts.onclick = () => loadHealth('accounts');
healthDevices.onclick = () => loadHealth('devices');
healthSpeed.onclick = () => loadHealth('speed');
slowdownDuration.oninput = slowdownUnit.onchange = validateSlowdown;
for (const [mode,button] of Object.entries(slowdownButtons)) button.onclick = () => loadHealth('slowdown',mode);
panelWatchToggle.onclick = () => loadHealth('panel-watch');
healthRecovery.onclick = () => loadHealth('recovery');
healthVerify.onclick = () => loadHealth('verify-backup');
$('#monitor-open-backup').onclick = () => openSetting('telegram-backups');
$('#monitor-more').onclick = () => { healthPageSize += 10; renderHealth(); };
$('#open-vpn-health').onclick = () => openSetting('vpn-health');

function capacityConfirmation(after) {
  const report = diagnosticsReport;
  if (report?.target !== selectedDiagnosticTarget || report.ocserv_active !== true) return null;
  if (selectedDiagnosticTarget !== 'local' && !(selectedDiagnosticTarget.startsWith('tunnel:')
      && report.automatic_gateway === true && report.local_exit === true)) return null;
  if (report.ocserv_max_clients === 16 && after === 64) return '16-to-64';
  if (report.ocserv_max_clients === 16 && after === 100) return '16-to-100';
  if (report.ocserv_max_clients === 64 && after === 100) return '64-to-100';
  return null;
}

function renderDiagnostics() {
  renderGatewayTraffic();
  $('#raise-capacity').classList.toggle('hidden', !capacityConfirmation(64));
  $('#raise-capacity-100').classList.toggle('hidden', !capacityConfirmation(100));
  const note = $('#diagnostic-note');
  const nodeTarget = /^[0-9a-f]{24}$/.test(selectedDiagnosticTarget);
  const publicOnly = ['primary','backup'].includes(selectedDiagnosticTarget);
  note.hidden = !diagnosticsReport || !(publicOnly || nodeTarget || selectedDiagnosticTarget.startsWith('tunnel:'));
  note.textContent = t(publicOnly ? 'endpointChecks97' : 'testExternal');
  if (!diagnosticsReport) {
    $('#diagnostic-list').replaceChildren();
    $('#resolver-list').replaceChildren();
    renderTunnelSpeed();
    for (const selector of ['#repair-network', '#repair-dns', '#dns-repair-hint']) $(selector).classList.add('hidden');
    return;
  }
  const result = diagnosticsReport;
  let fields = [['forwarding', 'testForwarding'], ['routing', 'testRoute'], ['nat', 'testNat'],
    ['udp_forwarding', 'udpForwarding'], ['udp_firewall', 'udpFirewall'],
    ['mobile_dpd', 'testMobileDpd'], ['tcp_fallback', 'testTcpFallback'], ['keepalive', 'testKeepalive'],
    ['dns', 'testDns'], ['https', 'testHttps'], ['udp', 'testUdp'], ['endpoint_dns', 'testEndpointDns'],
    ['endpoint_tcp', 'testEndpointTcp'], ['endpoint_tls', 'testEndpointTls']];
  // Shared subscription hosts only have externally observed endpoint checks.
  if (publicOnly) fields = fields.filter(([key]) => key.startsWith('endpoint_'));
  if (nodeTarget) fields.splice(fields.findIndex(([key]) => key === 'udp'), 0, ['tcp', 'nodeTcpCheck']);
  if (selectedDiagnosticTarget.startsWith('tunnel:')) {
    note.textContent = t('speedHint');
    fields = [['forwarding', 'testForwarding'], ['public_route', 'gatewayRoute'], ['relay_rules', 'gatewayNat'],
      ['hub_return_route', 'hubReturnRoute'], ['endpoint_dns', 'testEndpointDns'],
      ['endpoint_tcp', 'testEndpointTcp'], ['endpoint_tls', 'testEndpointTls']];
  }
  for (const [field, label] of [['roaming_allowed', 'roamingAllowed'],
    ['session_timeouts_disabled', 'sessionTimeoutsDisabled'], ['ocserv_active', 'ocservActive'],
    ['whatsapp_dns', 'whatsappDns'], ['whatsapp_tls', 'whatsappTls']]) {
    if (result[field] !== undefined) fields.push([field, label]);
  }
  const info = engineDetails(result.engine, result.local_engine, result.engine_comparison);
  const engines = [];
  if (nodeTarget || selectedDiagnosticTarget === 'local' || Object.hasOwn(result, 'engine')) {
    const local = selectedDiagnosticTarget === 'local' ||
      (selectedDiagnosticTarget.startsWith('tunnel:') && result.local_exit === true);
    engines.push(diagnosticRow('vpnEngine', local ? engineLabel(result.engine, true) || t('unknown') : info.running));
  }
  if (nodeTarget) {
    engines.push(diagnosticRow('mainEngine', info.main), diagnosticRow('engineFiles', t(info.state)));
  }
  if (Object.hasOwn(result, 'ocserv_version')) {
    engines.push(diagnosticRow('ocservVersion', result.ocserv_version || t('unknown')));
  }
  $('#diagnostic-list').innerHTML = engines.join('') + fields.map(([key, title]) => {
    const port = ['tcp','udp','udp_firewall'].includes(key) && result.udp_port ? ' · ' + result.udp_port : '';
    const value = typeof result[key] === 'boolean' ? result[key] : null;
    const status = value === null ? 'unknown' : key === 'udp_firewall'
      ? (value ? 'udpRuleFound' : 'udpRuleMissing') : (value ? 'testOk' : 'testFail');
    return diagnosticRow(t(title) + port, t(status), key === 'udp_firewall' ? null : value);
  }).join('');
  for (const [field, label] of [['reconnect_window', 'reconnectWindow'], ['ocserv_restarts', 'ocservRestarts']]) {
    if (result[field] !== undefined) $('#diagnostic-list').insertAdjacentHTML('beforeend', diagnosticRow(label, result[field]));
  }
  for (const [field, limit, label] of [['ocserv_queue', 'ocserv_backlog', 'ocservQueue'],
    ['ocserv_tasks', 'ocserv_tasks_max', 'ocservTasks'], ['ocserv_open_files', 'ocserv_open_files_max', 'ocservFiles']]) {
    if (!Number.isSafeInteger(result[field])) continue;
    const max = Number.isSafeInteger(result[limit]) ? result[limit] : null;
    const usage = result[field] + ' / ' + (max ?? t('unknown'));
    $('#diagnostic-list').insertAdjacentHTML('beforeend', diagnosticRow(label, usage, max && result[field] >= max ? false : null));
  }
  const extra = [];
  for (const [field, label] of [['gateway_probe_ms', 'gatewayProbeMs'], ['gateway_probe_attempts', 'gatewayProbeCount'],
    ['ocserv_connected', 'ocservClients'], ['ocserv_other_states', 'ocservOtherStates'],
    ['ocserv_max_clients', 'ocservMaxClients'], ['ocserv_rate_limit_ms', 'ocservRate'],
    ['ocserv_auth_timeout', 'ocservAuthTimeout']]) {
    const value = result[field];
    if (Number.isSafeInteger(value) && value >= 0) extra.push(diagnosticRow(label, field === 'gateway_probe_ms' ? value + ' ms' : value));
  }
  for (const [field, label] of [['ocserv_client_event_at', 'ocservLimitLog'], ['ocserv_file_event_at', 'ocservFilesLog'],
    ['ocserv_fork_event_at', 'ocservForkLog']]) {
    const stamp = result[field];
    if (Number.isSafeInteger(stamp) && stamp > 0 && stamp < 1e11)
      extra.push(diagnosticRow(label, new Date(stamp * 1000).toLocaleTimeString(locale())));
  }
  $('#diagnostic-list').insertAdjacentHTML('beforeend', extra.join(''));
  if (selectedDiagnosticTarget.startsWith('tunnel:')) {
    const pair = (first, second, unit = '') => [first, second].map(value => value == null ? t('unknown') : String(value) + unit).join(' / ');
    const timestamp = value => value ? new Date(value * 1000).toLocaleString(locale()) : t('unknown');
    const mib = value => value == null ? null : (value / 1048576).toFixed(2);
    const entries = [
      ['WireGuard MTU', result.wg_mtu ?? t('unknown')],
      ['gatewayReport', timestamp(result.gateway_report_at)],
      ['wgHandshake', timestamp(result.wg_handshake_at)],
      ['wgTransfer', pair(mib(result.wg_rx), mib(result.wg_tx), ' MiB')],
      ['gatewayResources', pair(result.cpu_pct, result.ram_pct, '%')],
      ['gatewayErrors', pair(result.rx_errors, result.tx_errors)],
      ['gatewayDrops', pair(result.rx_dropped, result.tx_dropped)],
      ['liveTcp', pair(result.tcp_rx_mbps, result.tcp_tx_mbps, ' Mbps')],
      ['liveUdp', pair(result.udp_rx_mbps, result.udp_tx_mbps, ' Mbps')],
      ['activeTransports', pair(result.sessions_dtls, result.sessions_tls)],
      ['legacyInterface', result.legacy_interface_present == null ? t('unknown') : t(result.legacy_interface_present ? 'interfacePresent' : 'interfaceAbsent')],
    ];
    $('#diagnostic-list').insertAdjacentHTML('beforeend', entries.map(([label, value]) => diagnosticRow(label, value)).join(''));
  }
  if (selectedDiagnosticTarget === 'local' || selectedDiagnosticTarget.startsWith('tunnel:')) {
    const unknown = t('unknown');
    let rows = diagnosticRow('mtuTarget', result.mtu_target ?? unknown)
      + diagnosticRow('mtuConfig', result.mtu_config ?? unknown, result.mtu_policy_ok)
      + diagnosticRow('mtuActive', result.mtu_sessions ? Object.entries(result.mtu_sessions).map(([name, mtu]) => name + ': ' + mtu).join(', ') || '—' : unknown);
    if (selectedDiagnosticTarget.startsWith('tunnel:')) {
      rows += diagnosticRow('mtuFit', result.mtu_compatible === false ? t('testFail') : result.mtu_compatible === true ? t('testOk') : unknown, result.mtu_compatible);
    }
    $('#diagnostic-list').insertAdjacentHTML('beforeend', rows);
  }
  $('#diagnostic-list').title = result.nat_detail || '';
  const local = selectedDiagnosticTarget === 'local';
  const repairable = result.forwarding === false || result.nat === false || result.udp_firewall === false || result.transport_update === true;
  $('#repair-network').classList.toggle('hidden', !local || !repairable);
  const resolvers = result.dns_resolvers || [];
  $('#resolver-list').innerHTML = resolvers.map(({address, ok, latency_ms, smart}) => {
    const status = smart ? t('qualitySmart') : ok === false ? t('dnsNoResponse') : ok === true
      ? [t('testOk'),Number.isFinite(latency_ms) ? qualityMs(latency_ms) : ''].filter(Boolean).join(' · ') : t('unknown');
    return '<li><span>' + escapeHtml(address) + '</span><b data-result="' + (ok === true ? 'true' : ok === false ? 'false' : 'null') + '">' + escapeHtml(status) + '</b></li>';
  }).join('');
  const dnsNeedsRepair = !resolvers.some(row => row.smart) && (result.dns === false || resolvers.some(row => row.ok === false));
  $('#repair-dns').classList.toggle('hidden', !local || !dnsNeedsRepair);
  $('#dns-repair-hint').classList.toggle('hidden', !local || !dnsNeedsRepair);
  renderTunnelSpeed();
}

function diagnosticRow(label, value, ok = null) {
  return '<li><span>' + escapeHtml(t(label)) + '</span><b data-result="' + ok + '">' + escapeHtml(String(value)) + '</b></li>';
}

function renderTunnelSpeed() {
  const button = $('#run-tunnel-speed');
  const status = $('#tunnel-speed-status');
  const list = $('#tunnel-speed-list');
  const visible = Boolean(diagnosticsReport?.automatic_gateway);
  button.classList.toggle('hidden', !visible);
  status.hidden = !visible;
  list.replaceChildren();
  if (!visible) return;
  const job = diagnosticsReport.speed_test || {};
  button.disabled = Boolean(speedPollTarget) || ['queued', 'running'].includes(job.phase);
  const title = {queued:'speedQueued', running:'speedRunning', complete:'speedComplete', failed:'speedFailed'}[job.phase] || 'speedUntested';
  status.textContent = t(title) + (job.error ? ' · ' + job.error : '');
  const rows = [
    ['idle_ping', 'speedPing'], ['loaded_ping', 'speedLoadedPing'],
    ['tcp_up', 'speedTcpUp'], ['tcp_down', 'speedTcpDown'],
    ['udp_up', 'speedUdpUp'], ['udp_down', 'speedUdpDown'],
  ].map(([key, title]) => {
    const measurement = job.results?.[key] || {};
    const values = [];
    if (measurement.mbps != null) values.push(measurement.mbps + ' Mbps');
    if (measurement.latency_ms != null) values.push(measurement.latency_ms + ' ms');
    if (measurement.jitter_ms != null) values.push('Jitter ' + measurement.jitter_ms + ' ms');
    if (measurement.loss_pct != null) values.push(measurement.loss_pct + '% ' + t('speedLoss'));
    if (measurement.retransmits != null) values.push(measurement.retransmits + ' ' + t('speedRetries'));
    return diagnosticRow(title, measurement.error || values.join(' · ') || t('speedUntested'));
  });
  if (job.last_success_at) rows.push(diagnosticRow('speedLastSuccess', new Date(job.last_success_at * 1000).toLocaleString(locale())));
  list.innerHTML = rows.join('');
}

async function pollTunnelSpeed(target, start = false) {
  if (speedPollTarget) return;
  speedPollTarget = target;
  renderTunnelSpeed();
  const path = '/api/diagnostics/tunnel-speed?gateway=' + encodeURIComponent(target.slice('tunnel:'.length));
  try {
    let job = await api(path, start ? 'POST' : 'GET', start ? {} : undefined);
    for (let attempt = 0; attempt < 48; attempt += 1) {
      if (diagnosticsReport && selectedDiagnosticTarget === target) {
        diagnosticsReport.speed_test = job;
        renderTunnelSpeed();
      }
      if (!['queued', 'running'].includes(job.phase)) break;
      await new Promise(resolve => setTimeout(resolve, 2200));
      job = await api(path);
    }
  } catch (error) {
    toast(error.message, true);
  } finally {
    speedPollTarget = null;
    renderTunnelSpeed();
  }
}
$('#run-tunnel-speed').onclick = () => pollTunnelSpeed(selectedDiagnosticTarget, true);

function gatewayFlow(first, last, protocol) {
  const delta = direction => {
    const key = protocol + '_' + direction;
    return Number.isSafeInteger(first[key]) && first[key] >= 0 && Number.isSafeInteger(last[key]) && last[key] >= first[key]
      ? last[key] - first[key] : null;
  };
  const rx = delta('rx'), tx = delta('tx');
  const status = rx === null || tx === null ? 'unknown' : rx ? (tx ? 'flowBoth' : 'flowInbound') : (tx ? 'flowOutbound' : 'flowIdle');
  return {rx, tx, status};
}

function renderGatewayTraffic() {
  const visible = selectedDiagnosticTarget.startsWith('tunnel:') && diagnosticsReport?.automatic_gateway !== false;
  if (!visible || gatewayMeasurement?.target !== selectedDiagnosticTarget) gatewayMeasurement = null;
  const measurement = gatewayMeasurement;
  const button = $('#gateway-traffic'), note = $('#gateway-traffic-note'), list = $('#gateway-traffic-result');
  button.classList.toggle('hidden', !visible);
  button.disabled = measurement?.state === 'trafficWaiting';
  note.hidden = !measurement;
  note.textContent = measurement ? fill(measurement.state, {seconds:measurement.seconds}) : '';
  list.hidden = !measurement?.last;
  list.replaceChildren();
  if (!measurement?.last) return;
  const {first, last} = measurement;
  const rows = ['tcp','udp'].map(protocol => {
    const {rx, tx, status} = gatewayFlow(first, last, protocol);
    const bytes = value => value === null ? t('unknown') : trafficText(value);
    return diagnosticRow(protocol.toUpperCase(), t(status) + ' · ' + bytes(rx) + ' / ' + bytes(tx));
  });
  rows.push(diagnosticRow('wgHandshake', last.wg_handshake_at ? dateText(last.wg_handshake_at, {dateStyle:'short', timeStyle:'medium'}) : t('unknown')));
  list.innerHTML = rows.join('');
}

$('#gateway-traffic').onclick = async () => {
  const target = selectedDiagnosticTarget;
  const current = {target, state:'trafficWaiting'};
  gatewayMeasurement = current;
  renderGatewayTraffic();
  const path = '/api/diagnostics/gateway-traffic?gateway=' + encodeURIComponent(target.slice('tunnel:'.length));
  const deadline = Date.now() + 75000;
  let first = null;
  try {
    while (gatewayMeasurement === current && Date.now() < deadline) {
      const sample = await api(path);
      if (gatewayMeasurement !== current) return;
      if (first && sample.sample_at > first.sample_at && sample.sample_at - first.sample_at <= 65) {
        const measured = ['tcp','udp'].some(protocol => gatewayFlow(first, sample, protocol).status !== 'unknown');
        Object.assign(current, {first, last:sample, seconds:sample.sample_at - first.sample_at, state:measured ? 'trafficWindow' : 'trafficMissing'});
        return;
      }
      if (sample.sample_at) first = sample;
      await new Promise(resolve => setTimeout(resolve, 3000));
    }
    current.state = 'trafficMissing';
  } catch (error) {
    current.state = 'trafficMissing';
    if (gatewayMeasurement === current) toast(error.message, true);
  } finally { renderGatewayTraffic(); }
};

async function testConnection() {
  const button = $('#run-diagnostics');
  if (button.disabled) return;
  const target = selectedDiagnosticTarget;
  const generation = ++diagnosticGeneration;
  setBusy(button, true);
  try {
    const report = await api(`/api/diagnostics?target=${encodeURIComponent(target)}`);
    if (selectedDiagnosticTarget === target && generation === diagnosticGeneration) {
      diagnosticsReport = report;
      renderDiagnostics();
      if (['queued', 'running'].includes(report.speed_test?.phase)) pollTunnelSpeed(target);
    }
  }
  catch (error) {
    if (generation === diagnosticGeneration) {
      clearDiagnostics();
      toast(error.message, true);
    }
  }
  finally { setBusy(button, false); }
}
$('#run-diagnostics').onclick = testConnection;
$('#raise-capacity').onclick = () => raiseCapacity(64, 'raiseCapacity');
$('#raise-capacity-100').onclick = () => raiseCapacity(100, 'raiseCapacity100');
async function raiseCapacity(after, title) {
  const buttons = [$('#raise-capacity'), $('#raise-capacity-100')];
  const test = $('#run-diagnostics');
  const confirm = capacityConfirmation(after);
  if (!confirm || buttons.some(button => button.disabled) || test.disabled) return;
  const generation = diagnosticGeneration;
  const target = selectedDiagnosticTarget;
  const message = fill('capacityConfirm', {before:diagnosticsReport.ocserv_max_clients, after});
  for (const button of buttons) setBusy(button, true);
  try {
    if (!await askAction({title, message, confirmLabel:title})) return;
    if (generation !== diagnosticGeneration || test.disabled || capacityConfirmation(after) !== confirm) return toast(t('capacity_changed'), true);
    // A lost response can mean the limit already changed. Require a new sample before offering it again.
    clearDiagnostics();
    test.disabled = true;
    try {
      const result = await api('/api/diagnostics/raise-capacity', 'POST', {confirm});
      if (result?.ocserv_max_clients !== after || result.changed !== true) return toast(t('capacity_changed'), true);
      toast(fill('capacitySaved', {after}));
    } finally { test.disabled = false; }
    if (target === selectedDiagnosticTarget) await testConnection();
  } catch (error) {
    toast(error.code?.startsWith('capacity_') ? error.message : t('capacity_failed'), true);
  } finally { for (const button of buttons) setBusy(button, false); }
}
async function applyTestedDns(button, path) {
  const controls = ['#repair-dns', '#repair-whatsapp-dns', '#default-dns', '#save-dns'].map(selector => $(selector));
  for (const control of controls) control.disabled = true;
  setBusy(button, true);
  try {
    const result = await api(path, 'POST', {});
    $('#dns-input').value = result.dns.join('\n');
    if (cachedState?.settings) cachedState.settings.dns = result.dns;
    toast(fill(result.changed ? 'dnsRepaired' : 'dnsAlreadyWorks', { servers:result.dns.join(', ') }));
    await testConnection();
  } catch (error) { toast(error.message, true); }
  finally {
    for (const control of controls) control.disabled = false;
    setBusy(button, false);
  }
}
$('#repair-dns').onclick = (event) => applyTestedDns(event.currentTarget, '/api/diagnostics/repair-dns');
$('#repair-whatsapp-dns').onclick = (event) => applyTestedDns(event.currentTarget, '/api/diagnostics/repair-whatsapp-dns');
$('#default-dns').onclick = (event) => applyTestedDns(event.currentTarget, '/api/dns/defaults');
$('#repair-network').onclick = async (event) => {
  const button = event.currentTarget;
  if (!await askAction({title:'repairNetwork', message:t('confirmRepair'), danger:true}) || button.disabled) return;
  setBusy(button, true);
  try {
    await api('/api/diagnostics/repair', 'POST', {});
    toast(t('repairDone'));
    $('#run-diagnostics').click();
  } catch (error) { toast(error.message, true); }
  finally { setBusy(button, false); }
};
function goToCustomerPage(page) {
  customerPage = page;
  renderUsers(cachedState?.users || []);
  // Keep the search and headings at the top after moving to another page.
  $('#customers').scrollIntoView({block:'start',behavior:'auto'});
}
$('#customer-page-prev').onclick=()=>goToCustomerPage(customerPage-1);
$('#customer-page-next').onclick=()=>goToCustomerPage(customerPage+1);
$('#customer-page-numbers').onclick=event=>{
  const button=event.target.closest('button[data-page]');
  if (button) goToCustomerPage(Number(button.dataset.page));
};
$('#customer-page-size').onchange=event=>{
  const size=Number(event.target.value);
  if (!customerPageSizes.includes(size)) return;
  customerPageSize=size;
  localStorage.setItem('oc-customer-page-size',String(size));
  goToCustomerPage(1);
};
$('#customer-search').oninput = $('#customer-filter').onchange = $('#tunnel-filter').onchange = () => {
  customerPage=1;
  renderUsers(cachedState?.users || []);
};
$('#customer-traffic-sort').onclick = () => {
  customerTrafficFirst = !customerTrafficFirst;
  goToCustomerPage(1);
};
document.addEventListener('visibilitychange', () => {
  if (document.hidden) return;
  if (expiryDueOnReturn) return onCustomerExpiry();
  if (cachedState) refreshCustomerRows();
  if (presenceView) renderPresence();
  if (customerRefreshSeconds) void runCustomerRefresh(false);
});
startCustomerRefresh();
setInterval(() => { if (cachedState && !document.hidden && ['customers','overview'].includes(document.body.dataset.view)) refreshCustomerRows(); }, 30000);
setInterval(() => { if (!document.hidden) void refreshUpdate(); }, 300000);

applyLanguage();
$('#refresh-customers').classList.add('panel-refreshing');
const openingState = load({ waitForTelemetry:true });
Promise.all([openingState, new Promise(resolve => setTimeout(resolve, 750))])
  .finally(() => $('#refresh-customers').classList.remove('panel-refreshing'));
// A cold release check performs external requests. Leave a worker available
// for subscriptions while the first customer snapshot and telemetry arrive.
void openingState.then(() => refreshUpdate());

/* Customer tools. The selected identities and review ticket exist only in this dialog. */
;(() => {
  const opener = document.getElementById('management81-open');
  if (!opener) return;
  const labels = {
    title:['Müşteri araçları','Customer tools','Управление клиентами','Müşderi gurallary'],
    batch:['Toplu işlem','Batch actions','Действия','Toparlaýyn amal'],
    groups:['Gruplar','Groups','Группы','Toparlar'],
    money:['Ücret','Pricing','Оплата','Töleg'],
    history:['Geçmiş','History','История','Taryh'],
    trash:['Çöp kutusu','Trash','Корзина','Sebet'],
    group:['Müşteri grubu','Customer group','Группа клиентов','Müşderi topary'],
    dealer:['Bayi','Reseller','Дилер','Diler'],
    groupsHint:['Gruba veya bayiye göre listele. Yeni ad vermek için müşterileri seçip toplu işlem yap.','Filter by group or reseller. Assign or rename a group by selecting customers in Batch actions.','Фильтр по группе или дилеру. Чтобы задать новое имя, выберите клиентов в разделе «Действия».','Topar ýa diler boýunça süz. Täze at bermek üçin toparlaýyn amalda müşderileri saýla.'],
    setGroup:['Grup ata','Assign group','Задать группу','Topar belle'],
    setDealer:['Bayi ata','Assign reseller','Назначить дилера','Diler belle'],
    remove:['Atamayı kaldır','Remove assignment','Снять назначение','Bellemäni aýyr'],
    unassigned:['Atanmamış','Unassigned','Не назначено','Bellenmedik'],
    newName:['Mevcut veya yeni ad','Existing or new name','Текущее или новое имя','Öňki ýa täze at'],
    kind:['İşlem','Action','Действие','Amal'],
    extend:['Süre uzat','Extend term','Продлить срок','Möhleti uzalt'],
    limit:['Cihaz limiti','Device limit','Лимит устройств','Enjam çägi'],
    pause:['Duraklat','Pause','Приостановить','Togtat'],
    resume:['Yeniden aç','Resume','Возобновить','Täzeden aç'],
    days:['Eklenecek gün','Days to add','Добавить дней','Goşuljak gün'],
    chosen:['Seçili','Selected','Выбрано','Saýlanan'],
    picked:['Seçilenleri göster','Show selected','Только выбранные','Saýlananlary görkez'],
    selectPage:['Sayfayı seç','Select page','Выбрать страницу','Sahypany saýla'],
    selectAll:['Tüm sonuçları seç','Select all matches','Выбрать все результаты','Ähli netijeleri saýla'],
    clear:['Temizle','Clear','Сбросить','Arassala'],
    previous:['Önceki','Previous','Назад','Öňki'],
    next:['Sonraki','Next','Далее','Indiki'],
    review:['Önizle','Preview','Просмотр','Öňünden gör'],
    back:['Geri','Back','Назад','Yza'],
    apply:['Değişiklikleri uygula','Apply changes','Применить изменения','Üýtgeşmeleri ulan'],
    undo:['Geri al','Undo','Отменить действие','Yzyna al'],
    confirmUndo:['İşlemin tamamını incele','Review the whole batch','Просмотреть всю операцию','Ähli amaly gözden geçir'],
    warning:['Duraklatılan hesapların açık bağlantıları kapanabilir.','Open sessions on paused accounts may close.','Открытые сеансы приостановленных аккаунтов могут завершиться.','Togtadylan hasaplaryň açyk birikmeleri ýapylyp biler.'],
    reviewHint:['Yalnız hazır satırlar uygulanır. Önizleme 5 dakika geçerli.','Only ready rows will be applied. Preview is valid for 5 minutes.','Будут изменены только готовые записи. Просмотр действует 5 минут.','Diňe taýýar ýazgylar üýtgär. Öňünden görüş 5 minut güýjünde.'],
    ready:['Hazır','Ready','Готово','Taýýar'],
    applied:['Uygulandı','Applied','Применено','Ulanyldy'],
    changed:['Kayıt değişti','Record changed','Запись изменена','Ýazgy üýtgedi'],
    unchanged:['Değişiklik yok','No change','Без изменений','Üýtgeşme ýok'],
    unlimited:['Süresiz','No expiry','Бессрочно','Möhletsiz'],
    expired:['Süresi doldu','Expired','Срок истёк','Möhleti gutardy'],
    out_of_range:['Sınır aşıldı','Out of range','Вне диапазона','Çäkden daşarda'],
    limit_busy:['Limiti tek tek incele','Review this limit separately','Проверьте лимит отдельно','Çägi aýratyn barla'],
    unavailable:['Uygun değil','Unavailable','Недоступно','Elýeterli däl'],
    failed:['Başarısız','Failed','Ошибка','Şowsuz'],
    finished:['İşlem sonuçları','Action results','Результаты','Amalyň netijeleri'],
    historyHint:['Son 20 işlem. Geri alma tüm işlemi inceler.','Last 20 batches. Undo reviews the whole batch.','Последние 20 операций. Отмена проверяет всю операцию.','Soňky 20 amal. Yzyna almak tutuş amaly barlaýar.'],
    trashHint:['Son 100 silinen hesap. Yeniden kullanılan adlar geri yüklenemez.','Last 100 deleted accounts. Reused names cannot be restored.','Последние 100 удалённых аккаунтов. Занятые имена нельзя восстановить.','Soňky 100 pozulan hasap. Gaýtadan ulanylan atlary dikeldip bolmaýar.'],
    restore:['Geri yükle','Restore','Восстановить','Dikelt'],
    purge:['Kalıcı sil','Delete permanently','Удалить навсегда','Düýpli poz'],
    restoreHint:['Hesap kapalı olarak, yeni parola ve bağlantılarla geri gelir. Bitiş tarihi, cihaz limiti, notlar ve gruplar korunur. Trafik sıfırlanır. Açmadan önce sunucu ve tünel yetkilerini kontrol et.','The account returns paused with a new password and links. Expiry, device limit, notes and groups are kept. Traffic resets. Check server and tunnel access before enabling.','Аккаунт будет приостановлен. Пароль и ссылки обновятся. Срок, лимит, заметки и группы сохранятся. Трафик обнулится. Перед включением проверьте доступ к серверам и туннелям.','Hasap togtadylan görnüşde täze parol we baglanyşyklar bilen dikeldiler. Möhlet, enjam çägi, bellikler we toparlar saklanar. Trafik nollanar. Açmazdan öň serwer we tunel rugsatlaryny barla.'],
    purgeHint:['Bu kaydı çöp kutusundan kalıcı olarak silmek geri alınamaz.','Permanently deleting this entry cannot be undone.','Запись будет удалена из корзины без возможности восстановления.','Sebetden düýpli pozulan bu ýazgyny yzyna alyp bolmaz.'],
    password:['Yeni VPN parolası','New VPN password','Новый пароль VPN','Täze VPN paroly'],
    restored:['Hesap kapalı olarak geri yüklendi. Yetkileri kontrol et.','Account restored in paused state. Check access.','Аккаунт восстановлен и приостановлен. Проверьте доступ.','Hasap togtadylan görnüşde dikeldildi. Rugsatlary barla.'],
    purged:['Kayıt kalıcı olarak silindi.','Entry permanently deleted.','Запись удалена навсегда.','Ýazgy düýpli pozuldy.'],
    empty:['Kayıt yok','No records','Нет записей','Ýazgy ýok'],
    waiting:['Lütfen bekle…','Please wait…','Подождите…','Garaşyň…'],
    refresh:['Listeyi yenile','Refresh list','Обновить список','Sanawy täzele'],
    management_invalid:['Seçimi ve değerleri kontrol et.','Check selection and values.','Проверьте выбор и значения.','Saýlawy we bahalary barla.'],
    management_changed:['Kayıt değişti veya önizleme eskidi. Yenile ve tekrar önizle.','Record changed or preview expired. Refresh and preview again.','Данные изменились или срок просмотра истёк. Обновите список и повторите просмотр.','Ýazgy üýtgedi ýa-da wagty gutardy. Sanawy täzeläp täzeden barla.'],
    management_conflict:['Kullanıcı adı yeniden kullanıldı.','Username has been reused.','Имя уже используется.','Ulanyjy ady gaýtadan ulanyldy.'],
    management_pending:['Silme henüz tamamlanmadı.','Deletion is still pending.','Удаление ещё не завершено.','Pozmak entek tamamlanmady.'],
    management_failed:['Sonuç doğrulanamadı. Tekrar denemeden önce listeyi ve geçmişi kontrol et.','Result not confirmed. Check the list and history before retrying.','Результат не подтверждён. Перед повтором проверьте список и историю.','Netije tassyklanmady. Gaýtalamazdan öň sanawy we taryhy barla.'],
    calcHint:['İki paket için aynı dönem uzunluğunu kullan. Bu hesaplama ödeme almaz ve hesabı değiştirmez.','Use the same term for both plans. This estimate does not charge or change the account.','Укажите одинаковый срок для обоих тарифов. Расчёт не списывает деньги и не меняет аккаунт.','Iki paket üçin hem şol bir möhleti ulan. Hasaplama töleg almaýar we hasaby üýtgetmeýär.'],
    current:['Mevcut paket','Current plan','Текущий тариф','Häzirki paket'],
    proposed:['Yeni paket','New plan','Новый тариф','Täze paket'],
    term:['Dönem (gün)','Term (days)','Срок (дни)','Möhlet (gün)'],
    left:['Kalan gün','Days left','Осталось дней','Galan günler'],
    credit:['Kalan ücret','Unused value','Остаток оплаты','Galan töleg'],
    cost:['Kalan günlerin yeni ücreti','New cost for remaining days','Новая цена за остаток срока','Galan günleriň täze bahasy'],
    difference:['Paket farkı','Plan difference','Разница тарифов','Paket tapawudy'],
    paid:['Fark için alınan ödeme','Payment toward difference','Оплаченная доплата','Tapawut üçin alnan töleg'],
    due:['Alınacak tutar','Amount due','К доплате','Alynmaly töleg'],
    refund:['İade tutarı','Refund due','К возврату','Gaýtarylmaly töleg'],
    calcError:['Tutarları ve kalan günü kontrol et.','Check prices and remaining days.','Проверьте суммы и оставшиеся дни.','Bahalary we galan günleri barla.']
  };
  for (const [index, code] of ['tr','en','ru','tk'].entries()) words[code].management81Title = labels.title[index];
  opener.dataset.i18n = 'management81Title';
  opener.textContent = t('management81Title');
  opener.hidden = false;
  const label = key => labels[key][['tr','en','ru','tk'].indexOf(language)];
  const esc = escapeHtml;
  const amount = (n) => customerFormats().integer.format(n);
  const date = (n) => n ? customerFormats().timestamp.format(n*1000) : label('unlimited');
  const tabs = ['batch','groups','money','history','trash'];
  const actions = ['extend','pause','resume','limit','group','dealer'];
  const button = (action, text, tone='') =>
    `<button type="button" class="button ${tone}" data-m81="${action}">${esc(text)}</button>`;
  const option = (value, text) => `<option value="${esc(value)}">${esc(text)}</option>`;
  const field = (title, control) => `<label><span>${esc(title)}</span>${control}</label>`;
  const request = async body => {
    // Leave time for the helper's deadline. Never automatically resubmit a timed-out change.
    const controller = new AbortController();
    const timer = setTimeout(()=>controller.abort(),60000);
    try { return await api('/api/management81','POST',body,{signal:controller.signal}); }
    finally { clearTimeout(timer); }
  };

  opener.addEventListener('click', () => {
    const dlg = document.createElement('dialog');
    dlg.className = 'modal';
    dlg.id = 'management81';
    dlg.setAttribute('aria-labelledby','m81-title');
    dlg.innerHTML = `<div class="m81-head"><h2 id="m81-title">${esc(label('title'))}</h2>
      <button type="button" class="button ghost" aria-label="${esc(label('refresh'))}" data-m81="refresh">↻</button>
      ${button('close',t('closeModal'),'ghost')}</div>
      <nav aria-label="${esc(label('title'))}">${tabs.map(k=>button(k,label(k),'ghost')).join('')}</nav>
      <p role="status" id="m81-alert" hidden></p>
      <div id="m81-body" tabindex="-1"></div><div id="m81-actions"></div>`;
    document.body.append(dlg);
    const find = id => dlg.querySelector('#m81-'+id);
    const byAction = key => dlg.querySelector(`[data-m81="${key}"]`);
    const body = find('body'), footer = find('actions'), alert = find('alert');
    let busy = false, users = [], names, view, draft, selected, groups;
    const message = (text='', danger=false) => {
      alert.hidden = !text;
      alert.classList.toggle('modal-error',danger);
      alert.textContent = text;
    };
    function screen(tab, html, controls='') {
      view = tab;
      byAction('refresh').hidden = view==='money';
      message();
      for (const key of tabs) byAction(key).setAttribute('aria-pressed',String(key===tab));
      body.innerHTML = html;
      footer.innerHTML = controls;
      body.scrollTop = 0;
      if (dlg.open) body.focus({preventScroll:true});
    }
    function reset() {
      users = (cachedState?.users || []).slice();
      names = new Map(users.map(user=>[user.username,user]));
      selected = new Map();
      draft = {kind:'extend',values:{extend:'30', limit:'1'},filter:'',query:'',page:1,picked:false};
      groups = [];
      for (const kind of ['group','dealer']) {
        const counts = new Map();
        for (const user of users) {
          const value = user[kind] || '';
          counts.set(value,(counts.get(value)||0)+1);
        }
        for (const value of [...counts.keys()].sort(customerFormats().names)) {
          groups.push({kind,value,count:counts.get(value)});
        }
      }
    }
    async function run(task) {
      if (busy) return;
      busy = true;
      dlg.setAttribute('aria-busy','true');
      const sections = [dlg.querySelector('nav'),body,footer,dlg.querySelector('.m81-head')];
      for (const section of sections) section.inert = true;
      message(label('waiting'));
      try {
        await task();
        if (alert.textContent === label('waiting')) message();
      } catch (error) {
        const code = error.code || error.message;
        message(label(Object.hasOwn(labels,code) ? code : 'management_failed'),true);
      } finally {
        busy = false;
        dlg.removeAttribute('aria-busy');
        for (const section of sections) section.inert = false;
        if (!dlg.contains(document.activeElement) || document.activeElement===dlg) body.focus({preventScroll:true});
      }
    }
    async function refresh() {
      if (!await syncCustomers({force:true})) throw new Error('management_failed');
      reset();
    }
    dlg.addEventListener('cancel',event=>{ if (busy) event.preventDefault(); });
    dlg.addEventListener('close',()=>dlg.remove(),{once:true});
    dlg.querySelector('nav').onclick = event => {
      const key = event.target.closest('button')?.dataset.m81;
      if (!busy && tabs.includes(key)) open(key);
    };
    byAction('close').onclick = () => dlg.close();
    byAction('refresh').onclick = () => {
      if (view==='trash' || view==='history') return open(view);
      void run(async()=>{
        await refresh();
        open(view);
      });
    };
    function open(tab) {
      if (tab==='batch') return batch();
      if (tab==='groups') return groupList();
      if (tab==='money') return calculator();
      screen(tab,'');
      void run(async()=>{
        const data = await request({action:'overview'});
        if (tab==='history') historyList(data.history);
        else trashList(data.trash);
      });
    }


    const status = user => {
      const current = customerAccountStatus(user);
      return current==='disabled' ? t('accountPaused') : current==='expired' ? label('expired') : t('active');
    };
    const numberField = (id, value, max, min=1) =>
      `<input id="m81-${id}" type="number" inputmode="numeric" min="${min}" max="${max}" required value="${esc(value)}">`;
    const searchBox = (value='') => `<input id="m81-search" type="search" autocomplete="off" value="${esc(value)}"
      placeholder="${esc(t('searchCustomers'))}" aria-label="${esc(t('searchCustomers'))}">`;
    function pager(info, go) {
      const nav = find('pager');
      nav.innerHTML = `<button type="button" class="button ghost" aria-label="${esc(label('previous'))}"
        ${info.page===1?'disabled':''}>‹</button><span>${amount(info.start)}–${amount(info.end)} / ${amount(info.total)}</span>
        <button type="button" class="button ghost" aria-label="${esc(label('next'))}" ${info.page===info.pages?'disabled':''}>›</button>`;
      nav.firstElementChild.onclick = () => go(info.page-1);
      nav.lastElementChild.onclick = () => go(info.page+1);
    }
    function groupList() {
      screen('groups',`<p class="muted">${esc(label('groupsHint'))}</p>
        <div class="m81-line">${button('setGroup',label('setGroup'))}${button('setDealer',label('setDealer'))}</div>
        <input id="m81-search" type="search" aria-label="${esc(label('groups'))}" placeholder="${esc(label('groups'))}">
        <div id="m81-list"></div>`,'<div id="m81-pager"></div>');
      const choose = (kind,filter) => {
        selected.clear();
        Object.assign(draft,{kind,filter,query:'',page:1,picked:false,remove:false,status:''});
        draft.values[kind] = '';
        batch();
      };
      byAction('setGroup').onclick = () => choose('group',null);
      byAction('setDealer').onclick = () => choose('dealer',null);
      function list(page) {
        const q = find('search').value.toLowerCase().trim();
        const matches = groups.filter(g=>!q || (g.value || label('unassigned')).toLowerCase().includes(q));
        const info = paginateCustomers(matches,page,20);
        find('list').innerHTML = info.rows.map(g=>`<button type="button" class="button ghost m81-between">
          <span><small>${esc(label(g.kind))}</small>${esc(g.value || label('unassigned'))}</span>
          <b>${amount(g.count)} ›</b></button>`).join('') || esc(label('empty'));
        Array.from(find('list').children).forEach((btn,i)=>{
          const group = info.rows[i];
          btn.onclick = () => choose(group.kind,group);
        });
        pager(info,list);
      }
      find('search').oninput = () => list(1);
      list(1);
    }
    function batch() {
      screen('batch',`<div class="m81-fields">
          ${field(label('kind'),`<select id="m81-kind">${actions.map(k=>option(k,label(k))).join('')}</select>`)}
          <div id="m81-param"></div>
        </div>
        ${draft.filter ? button('unfilter',label(draft.filter.kind)+' · '+(draft.filter.value||label('unassigned'))+' ×') : ''}
        <div class="m81-fields">${searchBox(draft.query)}
          <select id="m81-status" aria-label="${esc(t('customerFilter'))}">
          ${option('',t('allCustomers'))}${option('active',t('active'))}${option('expired',label('expired'))}
          ${option('disabled',t('accountPaused'))}</select>
        </div>
        <div class="m81-line m81-tools">${button('selectPage',label('selectPage'),'ghost')}
        ${button('selectAll',label('selectAll'),'ghost')}${button('clear',label('clear'),'ghost')}</div>
        <div id="m81-list"></div>`,`<div id="m81-pager"></div>
          <div class="m81-between">${button('picked','','ghost')}${button('review',label('review'),'primary')}</div>`);
      find('kind').value = draft.kind;
      find('status').value = draft.status || '';
      function param() {
        const kind = draft.kind;
        const value = draft.values[kind] || '';
        const assign = ['group','dealer'].includes(kind);
        if (assign) {
          find('param').innerHTML = field(label('newName'),`<input id="m81-value" list="m81-suggest" autocomplete="off"
            maxlength="48" value="${esc(value)}" required><datalist id="m81-suggest"></datalist>`) +
            `<label class="m81-check"><input id="m81-remove" type="checkbox">${esc(label('remove'))}</label>`;
          const remove = find('remove');
          remove.checked = Boolean(draft.remove);
          find('value').disabled = remove.checked;
          remove.onchange = () => { draft.remove = remove.checked; find('value').disabled = draft.remove; };
        } else {
          find('param').innerHTML = kind==='extend' ? field(label('days'),numberField('value',value,3650))
            : kind==='limit' ? field(label('limit'),numberField('value',value,10)) : '';
        }
        const input = find('value');
        if (input) {
          const suggest = () => {
            const query = input.value.toLowerCase();
            const results = [];
            for (const group of groups) {
              if (group.kind===kind && group.value && group.value.toLowerCase().includes(query)) {
                results.push(option(group.value,group.value));
                if (results.length>=60) break;
              }
            }
            find('suggest').innerHTML = results.join('');
          };
          input.oninput = () => { draft.values[kind]=input.value; if (assign) suggest(); };
          if (assign) suggest();
        }
      }
      find('kind').onchange = () => { draft.kind=find('kind').value; draft.remove=false; param(); };
      param();
      let info, available, matches;
      const chosen = u => selected.has(u.username);
      const selectable = u => u.profile_token && !chosen(u);
      function controls() {
        // A selection cannot cover more than 100 accounts, including earlier pages.
        available = matches.length>100 ? [] : matches.filter(selectable);
        const left = 100-selected.size;
        const pageCount = info.rows.filter(selectable).length;
        byAction('selectPage').disabled = !pageCount || pageCount>left;
        byAction('selectAll').disabled = !available.length || available.length>left;
        byAction('clear').disabled = !selected.size;
        byAction('review').disabled = !selected.size;
        const picked = byAction('picked');
        picked.textContent = label('chosen')+' · '+amount(selected.size)+' / 100';
        picked.title = label('picked');
        picked.setAttribute('aria-pressed',String(draft.picked));
        picked.disabled = !selected.size && !draft.picked;
        for (const input of find('list').querySelectorAll('input')) {
          const user = info.rows[input.dataset.row];
          input.checked = chosen(user);
          input.disabled = !user.profile_token || (!left && !input.checked);
        }
      }
      function list(page) {
        const q = draft.query.toLowerCase().trim(), group = draft.filter;
        const source = draft.picked ? [...selected.keys()].map(name=>names.get(name)) : users;
        matches = draft.picked ? source : source.filter(u=>{
          if (group && (u[group.kind]||'')!==group.value) return false;
          if (draft.status && customerAccountStatus(u)!==draft.status) return false;
          return !q || [u.username,u.note,u.group,u.dealer].some(s=>s && s.toLowerCase().includes(q));
        });
        info = paginateCustomers(matches,page,10);
        draft.page = info.page;
        find('list').innerHTML = info.rows.map((u,index)=>{
          const details = [status(u),remainingTime(u),label('limit')+' '+(u.max_same_clients ?? '—')];
          for (const key of ['group','dealer']) if (u[key]) details.push(label(key)+' · '+u[key]);
          return `<label class="m81-check"><input type="checkbox" data-row="${index}">
            <span>${esc(u.username)}<small>${esc(details.join(' · '))}</small></span></label>`;
        }).join('') || `<p class="muted">${esc(t('noMatchingCustomers'))}</p>`;
        find('search').disabled = find('status').disabled = draft.picked;
        if (byAction('unfilter')) byAction('unfilter').hidden = draft.picked;
        pager(info,p=>{ list(p); find('list').scrollIntoView({block:'start'}); });
        controls();
      }
      function select(user,checked) {
        const {username,profile_token} = user;
        if (!checked) selected.delete(username);
        else if (selectable(user) && selected.size<100) selected.set(username,{username,profile_token});
      }
      find('list').onchange = event => {
        const input = event.target;
        select(info.rows[input.dataset.row],input.checked);
        if (draft.picked) list(draft.page);
        else controls();
      };
      find('search').oninput = () => { draft.query=find('search').value; list(1); };
      find('status').onchange = () => { draft.status=find('status').value; list(1); };
      if (draft.filter) byAction('unfilter').onclick = () => { draft.filter=null; batch(); };
      byAction('picked').onclick = () => { draft.picked=!draft.picked; list(1); body.scrollTop=0; };
      byAction('clear').onclick = () => { selected.clear(); draft.picked=false; list(1); };
      byAction('selectPage').onclick = () => { info.rows.forEach(u=>select(u,true)); list(draft.page); };
      byAction('selectAll').onclick = () => { available.forEach(u=>select(u,true)); list(draft.page); };
      byAction('review').onclick = () => {
        const kind = draft.kind, input = find('value');
        if (input && !input.reportValidity()) return;
        const payload = {kind,members:[...selected.values()]};
        if (['limit','extend'].includes(kind)) payload.value = input.valueAsNumber;
        if (['group','dealer'].includes(kind)) {
          payload.value = draft.remove ? '' : input.value.trim();
          if (!draft.remove && !payload.value) return message(label('management_invalid'),true);
        }
        preview(payload);
      };
      list(draft.page);
    }


    const actionName = kind => label(actions.includes(kind) || kind==='undo' ? kind : 'kind');
    function details(row, kind) {
      const shown = record => {
        if (!record) return '—';
        const values = {
          pause:status(record), resume:status(record), extend:date(record.expires_at),
          limit:record.max_same_clients, group:record.group || label('unassigned'), dealer:record.dealer || label('unassigned')
        };
        if (kind==='extend') return values.extend+' · '+values.resume;
        if (actions.includes(kind)) return values[kind];
        return [values.resume,values.extend,label('limit')+' '+values.limit,label('group')+' · '+values.group,
          label('dealer')+' · '+values.dealer].join(' · ');
      };
      const before = shown(row.before), after = shown(row.after);
      const text = before===after ? before : before+' → '+after;
      const good = ['ready','applied'].includes(row.result);
      const outcome = Object.hasOwn(labels,row.result) ? label(row.result) : label('unavailable');
      return `<div class="m81-result"><div class="m81-between"><b>${esc(row.username)}</b>
        <span class="${good?'m81-good':'muted'}">${esc(outcome)}</span></div><small>${esc(text)}</small></div>`;
    }
    function preview(payload) {
      void run(async()=>{
        const {ticket,rows} = await request({...payload,action:'preview'});
        const changes = rows.filter(r=>r.result==='ready');
        const warning = payload.kind==='pause' || changes.some(row=>row.before?.status==='active' && row.after?.status==='disabled');
        const tab = payload.kind==='undo' ? 'history' : 'batch';
        screen(tab,`<div class="m81-between"><h3>${esc(label('review'))} · ${esc(actionName(payload.kind))}</h3>
          <b>${amount(changes.length)} / ${amount(rows.length)}</b></div>
          <p class="muted">${esc(label('reviewHint'))}</p>
          ${warning?`<p class="notice warning">${esc(label('warning'))}</p>`:''}
          <div id="m81-review">${rows.map(r=>details(r,payload.kind)).join('')}</div>`,
          button('back',t('cancel'),'ghost')+(changes.length && ticket ?
            button('apply',t('approveAction'),warning?'danger':'primary'):''));
        byAction('back').onclick = () => open(tab);
        const confirm = byAction('apply');
        if (confirm) confirm.onclick = () => {
          confirm.disabled=true;
          void run(async()=>{
            const done = await request({...payload,action:'apply',ticket});
            const changed = done.rows.filter(r=>r.result==='applied').length;
            screen('history',`<h3>${esc(label('finished'))} · ${esc(actionName(done.kind))} · ${amount(changed)} / ${amount(done.rows.length)}</h3>
              ${done.sessions_pending ? `<p class="notice warning">${esc(t('closingPending'))}</p>` : ''}
              <div id="m81-results">${done.rows.map(r=>details(r,done.kind)).join('')}</div>`,
              button('again',label('batch'))+button('records',label('history'),'primary'));
            byAction('again').onclick = batch;
            byAction('records').onclick = () => open('history');
            reset();
            await refresh();
          });
        };
      });
    }
    function historyList(history) {
      screen('history',`<p class="muted">${esc(label('historyHint'))}</p>${searchBox()}<div id="m81-list"></div>`);
      function list() {
        const query = find('search').value.toLowerCase().trim();
        find('list').innerHTML = history.map((entry,i)=>{
          const rows = entry.rows.filter(row=>row.username.toLowerCase().includes(query));
          if (!rows.length) return '';
          const applied = rows.filter(r=>r.result==='applied').length;
          return `<details><summary>${esc(actionName(entry.kind))} · ${amount(applied)} / ${amount(rows.length)}
            <small>${esc(date(entry.at))}</small></summary><div data-entry="${i}"></div></details>`;
        }).join('') || esc(label('empty'));
        for (const section of find('list').querySelectorAll('details')) {
          section.ontoggle = () => {
            const box = section.lastElementChild, entry = history[box.dataset.entry];
            if (!section.open || box.childElementCount) return;
            box.innerHTML = entry.rows.filter(row=>row.username.toLowerCase().includes(query)).map(row=>details(row,entry.kind)).join('');
            if (entry.undoable) {
              box.insertAdjacentHTML('beforeend',button('undo',label('undo')+' · '+label('confirmUndo')));
              box.lastElementChild.onclick = () => preview({kind:'undo',id:entry.id});
            }
          };
        }
      }
      find('search').oninput = list;
      list();
    }
    function trashList(trash) {
      screen('trash',`<p class="muted">${esc(label('trashHint'))}</p>${searchBox()}<div id="m81-list"></div>`);
      function list() {
        const query = find('search').value.toLowerCase().trim();
        const matches = trash.filter(r=>r.username.toLowerCase().includes(query));
        find('list').innerHTML = matches.map(item=>`<div class="m81-between"><span><b>${esc(item.username)}</b>
          <small>${esc(date(item.at))}</small>${item.blocked ? `<small>${esc(label('unavailable'))}</small>`:''}</span>
          <div class="m81-line">${item.blocked?'':button('restore',label('restore'))}${button('purge',label('purge'),'danger')}</div></div>`)
          .join('') || esc(label('empty'));
        Array.from(find('list').children).forEach((row,i)=>{
          row.onclick = event => {
            const action = event.target.closest('button')?.dataset.m81;
            if (action) confirmTrash(matches[i],action);
          };
        });
      }
      find('search').oninput = list;
      list();
    }
    function confirmTrash(item,action) {
      const restoring = action==='restore';
      screen('trash',`<h3>${esc(label(action))} · ${esc(item.username)}</h3>
        <p>${esc(date(item.at))} · ${esc(label('limit'))} ${amount(item.max_same_clients)} · ${esc(date(item.expires_at))}</p>
        <p class="notice warning">${esc(label(action+'Hint'))}</p>${restoring ?
          field(label('password'),'<input id="m81-password" type="password" maxlength="128" required autocomplete="new-password">'):''}`,
        button('back',t('cancel'),'ghost')+button('confirm',restoring?label(action):t('approveAction'),restoring?'primary':'danger'));
      byAction('back').onclick=()=>open('trash');
      byAction('confirm').onclick=()=>{
        if (restoring && !find('password').reportValidity()) return;
        byAction('confirm').disabled=true;
        const payload = {action,id:item.id};
        if (restoring) {
          payload.password = find('password').value;
          find('password').value = '';
        }
        void run(async()=>{
          await request(payload);
          if (restoring) await refresh();
          const data = await request({action:'overview'});
          trashList(data.trash);
          message(label(restoring?'restored':'purged'));
        });
      };
    }

    // Work in integer tenge (1/100 TMT), rounding the prorated difference once.
    function calculator() {
      const price = (key,initial) => field(label(key)+' · TMT',
        `<input type="text" inputmode="decimal" id="m81-${key}" maxlength="12" value="${initial}" autocomplete="off">`);
      screen('money',`<p class="muted">${esc(label('calcHint'))}</p>
        <div class="m81-fields">${price('current','150')}${price('proposed','250')}
          ${field(label('term'),numberField('term',30,3650))}${field(label('left'),numberField('left',20,3650,0))}
        </div>${price('paid','0')}<div id="m81-bill" role="status"></div>`);
      const cents = id => {
        const match = /^(\d{1,8})(?:[.,](\d{1,2}))?$/.exec(find(id).value.trim());
        return match ? Number(match[1])*100+Number((match[2]||'').padEnd(2,'0')) : NaN;
      };
      const formatter = new Intl.NumberFormat(locale(),{minimumFractionDigits:2,maximumFractionDigits:2});
      function evaluate() {
        const current = cents('current'), proposed = cents('proposed'), paid = cents('paid');
        const term = find('term').valueAsNumber, left = find('left').valueAsNumber;
        const bill = find('bill');
        if (![current,proposed,paid].every(Number.isFinite) || !find('term').validity.valid ||
            !find('left').validity.valid || left>term) {
          bill.textContent = label('calcError');
          return;
        }
        const prorate = price => Math.sign(price)*Math.round(Math.abs(price)*left/term);
        const difference = prorate(proposed-current), balance = difference-paid;
        const item = (key,value) => `<div class="m81-between" data-bill="${key}"><span>${esc(label(key))}</span>
          <b>${esc(formatter.format(value/100))} TMT</b></div>`;
        bill.innerHTML = item('credit',prorate(current))+item('cost',prorate(proposed))+
          item('difference',difference)+item(balance<0?'refund':'due',Math.abs(balance));
      }
      body.querySelectorAll('input').forEach(input=>{input.oninput=evaluate;});
      evaluate();
    }

    reset();
    batch();
    dlg.showModal();
  });
})();
