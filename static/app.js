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
    updateBanner: "↑ v{version} hazır",
    updateRunning: "Güncelleme yükleniyor. Panel kısa süreliğine yeniden başlayabilir.",
    updateFailed: "v{version} güncellemesi tamamlanamadı.",
    releaseInfo: "Kurulu v{current} · Yeni v{latest}",
    upToDate: "Panel güncel · v{version}",
    releaseUnavailable: "Kurulu v{version} · Yayın bilgisi alınamadı.",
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
    udpForwarding: "VPN UDP yönlendirme/NAT kuralları",
    udpFirewall: "Sunucu güvenlik duvarında UDP 443",
    testOk: "Sağlam",
    testFail: "Kontrol et",
    repairDone: "VPN trafik ve mobil yeniden bağlanma ayarları uygulandı. Gerekirse müşteriler yeniden bağlansın.",
    confirmRepair: "VPN ayarları onarılacak. VPN servisi yeniden başlarsa bağlı müşterilerin bağlantısı kısa süre kesilebilir. Devam edilsin mi?",
    panelName:'ANYCONNECT PANELİ',overview:'Genel bakış',customers:'Müşteriler',settings:'Ayarlar',activity:'Hareketler',panelVersion:'Panel sürümü',logout:'Çıkış yap',controlCenter:'KONTROL MERKEZİ',language:'Dil',lightTheme:'Açık tema',darkTheme:'Koyu tema',serverStatus:'SUNUCU DURUMU',loading:'Yükleniyor',checkingService:'Servis kontrol ediliyor',customerAccounts:'MÜŞTERİ HESAPLARI',activeAndDisabled:'Aktif ve devre dışı hesaplar',vpnAddress:'VPN ADRESİ',connectionPort:'Bağlantı portu:',domainWarning:'VPN alan adı sertifika ayarlarından bulunamadı. Profil URL’leri çalışmayabilir; kurulum betiğini aynı VPN alan adıyla güncelle.',authWarning:'VPN kullanıcı dosyası',authWarningEnd:'bulunamadı. Panelde oluşturulan hesaplar bağlanamayabilir.',accessManagement:'ERİŞİM YÖNETİMİ',addCustomer:'＋ Müşteri ekle',username:'Kullanıcı adı',vpnPassword:'VPN şifresi',passwordPlaceholder:'İstediğin parolayı yaz veya üret',generatePassword:'Güvenli şifre üret',deviceLimit:'Eşzamanlı cihaz sınırı',deviceLimitShort:'CİHAZ SINIRI',device1:'1 cihaz',device2:'2 cihaz',device3:'3 cihaz',device4:'4 cihaz',subscriptionTerm:'Abonelik süresi',byDays:'Gün sayısı',specificDate:'Bitiş tarihi',unlimited:'Sınırsız',days:'Gün',expiryDate:'Bitiş tarihi',createCustomer:'Müşteri oluştur',cancel:'Vazgeç',status:'DURUM',expiry:'BİTİŞ TARİHİ',profile:'ANYCONNECT PROFİLİ',actions:'İŞLEMLER',customersLoading:'Müşteriler yükleniyor…',serverSettings:'SUNUCU YAPILANDIRMASI',dnsNote:'DNS kaydı VPN servisini yeniden başlatır',subscriptionAndServers:'Sabit abonelik ve VPN sunucuları',subscriptionNote:'Bu adres ortak ve kişisel kurulum linklerinde kullanılır. XML, seçtiğin aktif VPN sunucusunu önce, yedeği sonra gösterir.',subscriptionBase:'Ana abonelik adresi',subscriptionRequired:'Müşteri oluşturmadan önce Ayarlar bölümünde ana abonelik adresini kaydet.',subscriptionExample:'Örnek: https://sub.example.com. HTTPS kullanan Fly.io gibi bir ters proxy adresi de girebilirsin.',primaryVpn:'Birincil VPN domain/IP',backupVpn:'Yedek VPN domain/IP',hostPlaceholder:'vpn.example.com veya IP',backupPlaceholder:'Yedek domain veya IP',port:'Port',backupPort:'Yedek port',activeServer:'Profilde ilk gösterilecek sunucu',primary:'Birincil',backup:'Yedek',saveServers:'Abonelik ve sunucuları kaydet',dnsServers:'DNS sunucuları',dnsHelp:'Her satıra bir IPv4 veya IPv6 adresi yaz',saveDns:'DNS ayarını kaydet',vpnService:'VPN servisi',serviceCheckNote:'Yeniden başlatmadan önce yapılandırmayı kontrol edebilirsin.',checkConfig:'Yapılandırmayı kontrol et',restartVpn:'VPN’i yeniden başlat',changePanelPassword:'Panel şifresini değiştir',currentPassword:'Mevcut panel şifresi',newPassword:'Yeni şifre',newPasswordPlaceholder:'İstediğin parolayı gir',updatePanelPassword:'Panel şifresini güncelle',adminActions:'YÖNETİCİ EYLEMLERİ',recentActivity:'Son hareketler',refresh:'Yenile',activityLoading:'Hareketler yükleniyor…',vpnLogs:'VPN servis günlükleri',chooseExpiry:'Süreyi nasıl belirlemek istiyorsun?',save:'Kaydet',unlimitedDate:'Sınırsız',unknown:'Bilinmiyor',serviceStartUnknown:'Başlangıç zamanı alınamadı',notConfigured:'Ayarlanmamış',noLogs:'Henüz kayıt yok.',noCustomers:'Henüz müşteri yok. İlk hesabı ekleyebilirsin.',noActivity:'Henüz yönetici hareketi yok.',done:'İşlem tamamlandı',active:'Aktif',expired:'Süresi doldu',disabled:'Devre dışı',stop:'Durdur',extend:'Süreyi uzat',enable:'Etkinleştir',unavailable:'Kullanılamıyor',term:'Süre',deviceLimitAction:'Cihaz sınırı',password:'Şifre',delete:'Sil',daysPrompt:'Aynı anda izin verilen cihaz sayısı (1-10):',limitInvalid:'Cihaz sınırı 1 ile 10 arasında olmalı.',confirmDelete:'“{user}” hesabı kalıcı olarak silinsin mi?',confirmDisable:'“{user}” hesabı devre dışı bırakılsın mı?',confirmRestart:'VPN servisi yeniden başlatılsın mı? Bağlı kullanıcıların bağlantısı kesilir.',passwordPrompt:'{user} için yeni VPN şifresi:',passwordInvalid:'Şifre boş olamaz; en fazla 128 karakter olabilir.',expiryInvalid:'Süre 1–3650 gün arasında olmalı.',dateRequired:'Bir bitiş tarihi seç.',createdCopied:'Müşteri eklendi. Giriş bilgileri ve profili panoya kopyalandı.',customerAdded:'Müşteri eklendi.',limitUpdated:'Eşzamanlı cihaz sınırı güncellendi.',customerDeleted:'Müşteri silindi.',enabledToast:'Hesap etkinleştirildi.',disabledToast:'Hesap durduruldu.',expiryUpdated:'Abonelik süresi güncellendi.',passwordUpdated:'VPN şifresi güncellendi.',dnsSaved:'DNS ayarları kaydedildi.',serversSaved:'Abonelik ve sunucular kaydedildi.',configValid:'Yapılandırma geçerli.',vpnRestarted:'VPN servisi yeniden başlatıldı.',creating:'Oluşturuluyor…',unlimitedTerm:'Sınırsız',expiryTitle:'Abonelik süresi: {user}',unnamed:'Kullanıcı',copyCredentials:'Kullanıcı adı: {user}\nVPN şifresi: {password}\nEşzamanlı cihaz sınırı: {limit}\nKişisel AnyConnect kurulum linki: {url}',eventAdd:'Müşteri oluşturuldu',eventDelete:'Müşteri silindi',eventDisable:'Müşteri durduruldu',eventEnable:'Müşteri etkinleştirildi',eventExpiry:'Abonelik süresi güncellendi',eventPassword:'VPN parolası yenilendi',eventDns:'DNS ayarları değiştirildi',eventRestart:'VPN servisi yeniden başlatıldı',eventNetwork:'Abonelik ve VPN uçları güncellendi'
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
    updateBanner: "↑ Доступна v{version}",
    updateRunning: "Установка обновления. Панель может ненадолго перезапуститься.",
    updateFailed: "Не удалось завершить обновление до v{version}.",
    releaseInfo: "Установлена v{current} · Новая v{latest}",
    upToDate: "Установлена актуальная версия · v{version}",
    releaseUnavailable: "Установлена v{version} · Информация о релизах недоступна.",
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
    udpForwarding: "Правила пересылки/NAT для UDP VPN",
    udpFirewall: "UDP 443 в брандмауэре сервера",
    testOk: "Работает",
    testFail: "Проверить",
    repairDone: "Настройки трафика и переподключения VPN применены. При необходимости клиентам нужно подключиться заново.",
    confirmRepair: "Настройки VPN будут исправлены. Если служба VPN перезапустится, активные подключения ненадолго прервутся. Продолжить?",
    panelName:'ПАНЕЛЬ ANYCONNECT',overview:'Обзор',customers:'Клиенты',settings:'Настройки',activity:'События',panelVersion:'Версия панели',logout:'Выйти',controlCenter:'ЦЕНТР УПРАВЛЕНИЯ',language:'Язык',lightTheme:'Светлая тема',darkTheme:'Тёмная тема',serverStatus:'СОСТОЯНИЕ СЕРВЕРА',loading:'Загрузка',checkingService:'Проверяем службу',customerAccounts:'АККАУНТЫ КЛИЕНТОВ',activeAndDisabled:'Активные и отключённые аккаунты',vpnAddress:'АДРЕС VPN',connectionPort:'Порт подключения:',domainWarning:'Домен VPN не найден в настройках сертификата. Ссылки профилей могут не работать; обновите установщик с тем же доменом VPN.',authWarning:'Файл пользователей VPN',authWarningEnd:'не найден. Созданные в панели аккаунты могут не подключаться.',accessManagement:'УПРАВЛЕНИЕ ДОСТУПОМ',addCustomer:'＋ Добавить клиента',username:'Имя пользователя',vpnPassword:'Пароль VPN',passwordPlaceholder:'Введите пароль или сгенерируйте его',generatePassword:'Создать надёжный пароль',deviceLimit:'Лимит одновременных устройств',deviceLimitShort:'ЛИМИТ УСТРОЙСТВ',device1:'1 устройство',device2:'2 устройства',device3:'3 устройства',device4:'4 устройства',subscriptionTerm:'Срок подписки',byDays:'Количество дней',specificDate:'Дата окончания',unlimited:'Без ограничений',days:'Дни',expiryDate:'Дата окончания',createCustomer:'Создать клиента',cancel:'Отмена',status:'СТАТУС',expiry:'ДАТА ОКОНЧАНИЯ',profile:'ПРОФИЛЬ ANYCONNECT',actions:'ДЕЙСТВИЯ',customersLoading:'Загрузка клиентов…',serverSettings:'НАСТРОЙКИ СЕРВЕРА',dnsNote:'Изменение DNS перезапустит службу VPN',subscriptionAndServers:'Постоянная подписка и серверы VPN',subscriptionNote:'Этот адрес используется в общих и личных ссылках настройки. В XML сначала указан активный VPN-сервер, затем резервный.',subscriptionBase:'Основной адрес подписки',subscriptionRequired:'Перед созданием клиента сохраните основной адрес подписки в настройках',subscriptionExample:'Пример: https://sub.example.com. Можно указать HTTPS-адрес обратного прокси, например Fly.io.',primaryVpn:'Основной домен/IP VPN',backupVpn:'Резервный домен/IP VPN',hostPlaceholder:'vpn.example.com или IP',backupPlaceholder:'Резервный домен или IP',port:'Порт',backupPort:'Резервный порт',activeServer:'Первый сервер в профиле',primary:'Основной',backup:'Резервный',saveServers:'Сохранить подписку и серверы',dnsServers:'DNS-серверы',dnsHelp:'Укажите по одному IPv4 или IPv6 адресу в строке',saveDns:'Сохранить DNS',vpnService:'Служба VPN',serviceCheckNote:'Перед перезапуском можно проверить конфигурацию.',checkConfig:'Проверить конфигурацию',restartVpn:'Перезапустить VPN',changePanelPassword:'Изменить пароль панели',currentPassword:'Текущий пароль панели',newPassword:'Новый пароль',newPasswordPlaceholder:'Введите новый пароль',updatePanelPassword:'Обновить пароль панели',adminActions:'ДЕЙСТВИЯ АДМИНИСТРАТОРА',recentActivity:'Последние события',refresh:'Обновить',activityLoading:'Загрузка событий…',vpnLogs:'Журнал службы VPN',chooseExpiry:'Как задать срок?',save:'Сохранить',unlimitedDate:'Без ограничений',unknown:'Неизвестно',serviceStartUnknown:'Время запуска недоступно',notConfigured:'Не настроено',noLogs:'Записей пока нет.',noCustomers:'Клиентов пока нет. Создайте первый аккаунт.',noActivity:'Действий администратора пока нет.',done:'Выполнено',active:'Активен',expired:'Срок истёк',disabled:'Отключён',stop:'Отключить',extend:'Продлить',enable:'Включить',unavailable:'Недоступно',term:'Срок',deviceLimitAction:'Лимит устройств',password:'Пароль',delete:'Удалить',daysPrompt:'Количество одновременных устройств (1–10):',limitInvalid:'Лимит устройств должен быть от 1 до 10.',confirmDelete:'Удалить аккаунт «{user}» без возможности восстановления?',confirmDisable:'Отключить аккаунт «{user}»?',confirmRestart:'Перезапустить VPN? Подключённые клиенты отключатся.',passwordPrompt:'Новый пароль VPN для {user}:',passwordInvalid:'Пароль не может быть пустым и должен содержать не более 128 символов.',expiryInvalid:'Срок должен быть от 1 до 3650 дней.',dateRequired:'Выберите дату окончания.',createdCopied:'Клиент создан. Данные для входа и профиль скопированы.',customerAdded:'Клиент добавлен.',limitUpdated:'Лимит одновременных устройств обновлён.',customerDeleted:'Клиент удалён.',enabledToast:'Аккаунт включён.',disabledToast:'Аккаунт отключён.',expiryUpdated:'Срок подписки обновлён.',passwordUpdated:'Пароль VPN обновлён.',dnsSaved:'Настройки DNS сохранены.',serversSaved:'Подписка и серверы сохранены.',configValid:'Конфигурация корректна.',vpnRestarted:'Служба VPN перезапущена.',creating:'Создание…',unlimitedTerm:'Без ограничений',expiryTitle:'Срок подписки: {user}',unnamed:'Пользователь',copyCredentials:'Имя пользователя: {user}\nПароль VPN: {password}\nЛимит одновременных устройств: {limit}\nЛичная ссылка для настройки AnyConnect: {url}',eventAdd:'Создан клиент',eventDelete:'Клиент удалён',eventDisable:'Клиент отключён',eventEnable:'Клиент включён',eventExpiry:'Срок подписки обновлён',eventPassword:'Пароль VPN обновлён',eventDns:'Настройки DNS изменены',eventRestart:'Служба VPN перезапущена',eventNetwork:'Обновлены подписка и VPN-серверы'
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
    updateBanner: "↑ v{version} available",
    updateRunning: "Installing the update. The panel may briefly restart.",
    updateFailed: "The update to v{version} did not complete.",
    releaseInfo: "Installed v{current} · New v{latest}",
    upToDate: "Panel is up to date · v{version}",
    releaseUnavailable: "Installed v{version} · Release information unavailable.",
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
    udpForwarding: "VPN UDP forwarding/NAT rules",
    udpFirewall: "UDP 443 in server firewall",
    testOk: "Passed",
    testFail: "Check",
    repairDone: "VPN traffic and mobile reconnect settings applied. Clients may need to reconnect.",
    confirmRepair: "VPN settings will be repaired. Restarting the VPN service may briefly disconnect connected customers. Continue?",
    panelName:'ANYCONNECT PANEL',overview:'Overview',customers:'Customers',settings:'Settings',activity:'Activity',panelVersion:'Panel version',logout:'Sign out',controlCenter:'CONTROL CENTER',language:'Language',lightTheme:'Light theme',darkTheme:'Dark theme',serverStatus:'SERVER STATUS',loading:'Loading',checkingService:'Checking service',customerAccounts:'CUSTOMER ACCOUNTS',activeAndDisabled:'Active and disabled accounts',vpnAddress:'VPN ADDRESS',connectionPort:'Connection port:',domainWarning:'The VPN domain was not found in the certificate settings. Profile URLs may not work; update the installer with the same VPN domain.',authWarning:'VPN user file',authWarningEnd:'was not found. Accounts created in the panel may not connect.',accessManagement:'ACCESS MANAGEMENT',addCustomer:'＋ Add customer',username:'Username',vpnPassword:'VPN password',passwordPlaceholder:'Enter a password or generate one',generatePassword:'Generate secure password',deviceLimit:'Concurrent device limit',deviceLimitShort:'DEVICE LIMIT',device1:'1 device',device2:'2 devices',device3:'3 devices',device4:'4 devices',subscriptionTerm:'Subscription term',byDays:'Number of days',specificDate:'Expiry date',unlimited:'Unlimited',days:'Days',expiryDate:'Expiry date',createCustomer:'Create customer',cancel:'Cancel',status:'STATUS',expiry:'EXPIRY DATE',profile:'ANYCONNECT PROFILE',actions:'ACTIONS',customersLoading:'Loading customers…',serverSettings:'SERVER SETTINGS',dnsNote:'Changing DNS restarts the VPN service',subscriptionAndServers:'Stable subscription and VPN servers',subscriptionNote:'This address is used in shared and personal setup links. The XML lists the selected active VPN server first, then the backup.',subscriptionBase:'Primary subscription URL',subscriptionRequired:'Save the primary subscription URL in Settings before creating a customer.',subscriptionExample:'Example: https://sub.example.com. An HTTPS reverse proxy address such as Fly.io is supported.',primaryVpn:'Primary VPN domain/IP',backupVpn:'Backup VPN domain/IP',hostPlaceholder:'vpn.example.com or IP',backupPlaceholder:'Backup domain or IP',port:'Port',backupPort:'Backup port',activeServer:'Server listed first in profile',primary:'Primary',backup:'Backup',saveServers:'Save subscription and servers',dnsServers:'DNS servers',dnsHelp:'Enter one IPv4 or IPv6 address per line',saveDns:'Save DNS settings',vpnService:'VPN service',serviceCheckNote:'Check the configuration before restarting.',checkConfig:'Check configuration',restartVpn:'Restart VPN',changePanelPassword:'Change panel password',currentPassword:'Current panel password',newPassword:'New password',newPasswordPlaceholder:'Enter the new password',updatePanelPassword:'Update panel password',adminActions:'ADMIN ACTIONS',recentActivity:'Recent activity',refresh:'Refresh',activityLoading:'Loading activity…',vpnLogs:'VPN service logs',chooseExpiry:'How do you want to set the term?',save:'Save',unlimitedDate:'Unlimited',unknown:'Unknown',serviceStartUnknown:'Start time unavailable',notConfigured:'Not configured',noLogs:'No logs yet.',noCustomers:'No customers yet. Add the first account.',noActivity:'No administrator activity yet.',done:'Done',active:'Active',expired:'Expired',disabled:'Disabled',stop:'Disable',extend:'Extend term',enable:'Enable',unavailable:'Unavailable',term:'Term',deviceLimitAction:'Device limit',password:'Password',delete:'Delete',daysPrompt:'Concurrent device limit (1–10):',limitInvalid:'Device limit must be from 1 to 10.',confirmDelete:'Permanently delete account “{user}”?',confirmDisable:'Disable account “{user}”?',confirmRestart:'Restart the VPN service? Connected users will be disconnected.',passwordPrompt:'New VPN password for {user}:',passwordInvalid:'Password cannot be empty and must be 128 characters or fewer.',expiryInvalid:'Term must be from 1 to 3650 days.',dateRequired:'Choose an expiry date.',createdCopied:'Customer added. Login details and profile copied to clipboard.',customerAdded:'Customer added.',limitUpdated:'Concurrent device limit updated.',customerDeleted:'Customer deleted.',enabledToast:'Account enabled.',disabledToast:'Account disabled.',expiryUpdated:'Subscription term updated.',passwordUpdated:'VPN password updated.',dnsSaved:'DNS settings saved.',serversSaved:'Subscription and servers saved.',configValid:'Configuration is valid.',vpnRestarted:'VPN service restarted.',creating:'Creating…',unlimitedTerm:'Unlimited',expiryTitle:'Subscription term: {user}',unnamed:'User',copyCredentials:'Username: {user}\nVPN password: {password}\nConcurrent device limit: {limit}\nPersonal AnyConnect setup link: {url}',eventAdd:'Customer created',eventDelete:'Customer deleted',eventDisable:'Customer disabled',eventEnable:'Customer enabled',eventExpiry:'Subscription term updated',eventPassword:'VPN password reset',eventDns:'DNS settings changed',eventRestart:'VPN service restarted',eventNetwork:'Subscription and VPN endpoints updated'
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
    nodeConfirmRemove:'{name} node’u panelden kaldırılsın mı? Bu node’un hesap eşitleme erişimi iptal edilir.',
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
    nodeConfirmRemove:'Remove {name} from the panel? Its account sync access will be revoked.',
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
    nodeConfirmRemove:'Удалить {name} из панели? Доступ к синхронизации аккаунтов будет отозван.',
    nodeRemoved:'Узел удалён.',
  },
};
const dashboardWords = {
  tr: { panelMenu:'Menü', copySharedSetup:'Ortak kurulum linkini kopyala', nodeReveal:'Kayıt anahtarı',
    nodeRecover:'Yeni kayıt anahtarı oluştur', nodeKeyWaiting:'Anahtar, node yeniden iletişim kurunca görünecek.',
    nodeSaved:'Node kaydedildi. Kayıt anahtarı göz düğmesinde.', testServer:'Test edilecek VPN sunucusu',
    testLocal:'Ana panel sunucusu', testEndpointDns:'Alan adı çözümleme', testEndpointTcp:'VPN TCP erişimi',
    testEndpointTls:'TLS sertifikası doğrulama', testExternal:'Node iç kontrolleri son raporundan gelir. Bağlantı kurtarma ayarları için node kurulum betiğini güncelle.',
    nodeMetricsWait:'Ölçüm bekleniyor. Bu VPS’te güncel node kurulumunu çalıştır.',
    nodeVersion:"Node sürümü",
    nodeUpdate:"Node’u güncelle",
    nodeUpdateAvailable:"v{version} yüklenebilir",
    nodeUpdateCurrent:"Güncel",
    nodeUpdateConfirm:"“{name}” node’una v{version} yüklensin mi?",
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
    testEndpointTls:'TLS certificate validation', testExternal:'Node internal checks come from its latest report. Rerun the current node installer to apply connection recovery settings.',
    nodeMetricsWait:'Waiting for metrics. Run the current node installer on this VPS.',
    nodeVersion:"Node version",
    nodeUpdate:"Update node",
    nodeUpdateAvailable:"v{version} is available",
    nodeUpdateCurrent:"Up to date",
    nodeUpdateConfirm:"Install v{version} on “{name}”?",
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
    testEndpointTls:'Проверка сертификата TLS', testExternal:'Внутренние проверки узла берутся из последнего отчёта. Для применения настроек восстановления соединения запустите актуальный установщик узла.',
    nodeMetricsWait:'Ожидание данных. Запустите актуальный установщик узла на этом VPS.',
    nodeVersion:"Версия узла",
    nodeUpdate:"Обновить узел",
    nodeUpdateAvailable:"Доступна версия {version}",
    nodeUpdateCurrent:"Актуальная версия",
    nodeUpdateConfirm:"Установить версию {version} на узел «{name}»?",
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
  updateBanner: "↑ v{version} elýeterli",
  updateRunning: "Täzelenme gurnalýar. Panel gysga wagtlyk gaýtadan işe girizilip biler.",
  updateFailed: "v{version} wersiýasyna täzelenme tamamlanmady.",
  releaseInfo: "Gurnalan v{current} · Täze v{latest}",
  upToDate: "Panel täzelendi · v{version}",
  releaseUnavailable: "Gurnalan v{version} · Täze wersiýa barada maglumat ýok.",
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
  confirmDelete: "«{user}» hasaby hemişelik pozulsynmy?",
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
  nodeConfirmRemove: "{name} panelden aýrylsynmy? Hasaplary deňleşdirmäge bolan rugsady ýatyrylar.",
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
  testExternal: "Node barlaglary soňky hasabatdan alyndy. Birikmäni dikeldiş sazlamalaryny ulanmak üçin häzirki node gurnaýjysyny gaýtadan işlediň.",
  nodeMetricsWait: "Görkezijilere garaşylýar. Şu VPS-de häzirki node gurnaýjysyny işlediň.",
  nodeVersion: "Node wersiýasy",
  nodeUpdate: "Node serwerini täzele",
  nodeUpdateAvailable: "v{version} elýeterli",
  nodeUpdateCurrent: "Iň täze wersiýa",
  nodeUpdateConfirm: "«{name}» serwerinde v{version} gurnalsynmy?",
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
  generalRouteHelp: ['Bu seçim yalnızca tünel atanmamış hesaplar içindir. Müşterileri taşımak için hedef tünelin kartını kullan.','Only unassigned accounts use these settings. To move customers, use the target tunnel’s card.','Эти настройки действуют только для клиентов без туннеля. Переносите клиентов в карточке нужного туннеля.','Bu sazlama diňe tunel bellenmedik hasaplar üçin. Müşderileri geçirmek üçin degişli tuneliň kartasyny ulanyň.'],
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
  qualityHint: ["Sunucu en fazla iki açık oturuma küçük ICMP paketleri ve geçerli MTU boyutunda paketler gönderir. VPN ayarları değişmez.","The server sends small ICMP packets and full MTU probes to up to two active sessions. VPN settings stay unchanged.","Сервер отправит небольшие ICMP-пакеты и пакеты размером с MTU максимум в два активных сеанса. Настройки VPN сохранятся.","Serwer iki aktiw sessiýa çenli kiçi ICMP paketlerini we MTU ölçegindäki paketleri iberer. VPN sazlamalary üýtgemez."],
  qualityStart: ["Oturumu test et","Test session","Проверить сеанс","Sessiýany barla"],
  qualityClose: ["Kapat","Close","Закрыть","Ýap"],
  qualityChanged: ["Oturum değişti veya ölçülemedi. Çevrimiçi listeyi yenile.","Session changed or unavailable. Refresh the online list.","Сеанс изменился или недоступен. Обновите список подключений.","Sessiýa üýtgedi ýa-da elýeterli däl. Sanawy täzeläň."],
  qualityNoReply: ["ICMP yanıtı yok. Cihaz ping’i engelliyor olabilir. Kayıp oranı belirlenemedi.","No ICMP reply. The device may block ping. Loss is unknown.","Нет ответа ICMP. Устройство может блокировать ping. Потери неизвестны.","ICMP jogaby ýok. Enjam ping-i bloklap biler. Ýitgi näbelli."],
  qualityMtuMiss: ["Büyük pakete yanıt yok","No large packet reply","Нет ответа на большой пакет","Uly pakete jogap ýok"],
  qualityPacket: ["Yanıt / gönderilen","Replies / sent","Ответы / отправлено","Jogap / iberilen"],
  qualitySample: ["Ölçülen oturum","Sessions tested","Проверено сеансов","Barlanan sessiýalar"],
  qualityChanges: ["DTLS / TLS dağılımı değişti","DTLS / TLS mix changed","Изменилось соотношение DTLS / TLS","DTLS / TLS paýy üýtgedi"],
  qualityLogs: ["Son {window} kayıtta {count} sanal sunucu UDP uyarısı gruplandı. Bu uyarı tek başına DTLS kesintisi göstermez.","Grouped {count} virtual host UDP warnings in the latest {window} records. This warning alone does not establish a DTLS outage.","В последних {window} записях сгруппировано предупреждений UDP для виртуальных хостов — {count}. Это само по себе не доказывает сбой DTLS.","Soňky {window} ýazgyda wirtual serweriň {count} UDP duýduryşy toparlandy. Diňe şu duýduryş DTLS kesilmesini aňlatmaýar."],
  qualityHistory: ["Bağlantı geçmişi · 24 saat","Connection history · 24 hours","История соединений · 24 часа","Birikme taryhy · 24 sagat"],
  qualityHistoryHint: ["Tüm sunuculardaki manuel oturum ve VPN testlerinin saatlik toplamları. Tekrar ölçülen oturumlar yeniden sayılır.","Hourly totals for manual session and VPN checks across all servers. Repeated samples count again.","Почасовые суммы ручных проверок сеансов и VPN на всех серверах. Повторные замеры учитываются снова.","Ähli serwerlerde el bilen geçirilen sessiýa we VPN synaglarynyň sagatlyk jemi. Gaýtalanan ölçegler täzeden sanalýar."],
  qualityIssues: ["Kısmi kayıp · Yanıtsız · MTU yanıtsız","Partial loss · No reply · MTU unanswered","Частичная потеря · Нет ответа · Нет ответа MTU","Bölekleýin ýitgi · Jogapsyz · MTU jogapsyz"],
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
  probeTimeout: ['TLS bağlantısı zaman aşımına uğradı','TLS handshake timed out','Время ожидания соединения TLS истекло','TLS birikmesine garaşmak wagty gutardy'],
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
  tunnelAccessHint: ['Atananlar yalnızca seçtiğin tüneli kullanır. Ortak bağlantı yerine kişisel kurulum bağlantılarını paylaş.','Assigned customers can only use their chosen tunnel. Share personal setup links instead of the shared link.','Назначенные клиенты могут использовать только свой туннель. Отправьте им личные ссылки для настройки вместо общей.','Bellenen müşderiler diňe saýlanan tuneli ulanyp biler. Umumy salgynyň ýerine şahsy gurnama salgylaryny paýlaşyň.'],
  tunnelMoveHint: ['Mevcut üyeler işaretli kalır. Çıkarmak için müşterinin menüsünde Müşteri tüneli seç.','Existing members stay selected. To unassign one, choose Customer tunnel in their menu.','Текущие участники останутся в списке. Чтобы отвязать клиента, выберите «Туннель клиента» в его меню.','Häzirki agzalar saýlanan bolup galar. Aýyrmak üçin müşderiniň menýusyndan «Müşderiniň tuneli» saýlaň.'],
  tunnelAll: ['Tüm tüneller','All tunnels','Все туннели','Ähli tuneller'],
  tunnelCount: ['{count} müşteri','{count} customers','Клиентов · {count}','{count} müşderi'],
  tunnelTransfer: ['Taşınacak hesapları onaylıyorum.','I confirm these transfers.','Подтверждаю перенос клиентов.','Geçiriljek hasaplary tassyklaýaryn.'],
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
  tunnelReconnect: ['Atanan hesaplar yalnızca seçilen tüneli kullanabilir. Diğer bağlantılar kesilebilir. Gerekirse müşteriler kişisel kurulum bağlantısından profili tekrar içe aktarıp yeniden bağlanmalı.','Assigned customers can only use their selected tunnel. Other connections may drop. They may need to reimport their profile from their personal setup link and reconnect.','Назначенные клиенты смогут использовать только выбранный туннель. Другие подключения могут прерваться. При необходимости клиентам следует заново импортировать профиль по личной ссылке и подключиться.','Bellenen müşderiler diňe saýlanan tuneli ulanyp biler. Beýleki birikmeler kesilip biler. Zerur bolsa, müşderiler şahsy gurnama salgysyndan profili täzeden import edip, gaýtadan birikmeli.'],
  tunnelReleaseWarning: ['Hesabı tünelden çıkarıp genel VPN erişimini açıyorum.','I am unassigning this account and restoring general VPN access.','Я отвязываю эту учётную запись и возвращаю ей общий доступ к VPN.','Hasaby tunelden aýryp, umumy VPN elýeterliligini açýaryn.'],
  tunnelListSaved: ['Tünel müşteri listesi güncellendi','Tunnel customer list updated','Список клиентов туннеля обновлён','Tuneliň müşderi sanawy täzelendi'],
  tunnelMoved: ['Müşterinin VPN tüneli değiştirildi','Customer tunnel updated','Туннель клиента изменён','Müşderiniň VPN tuneli üýtgedildi'],
  tunnelSessionsPending: ['Tünel ataması kaydedildi. Önceki oturumların kapandığı henüz doğrulanamadı.','Tunnel assignment saved. Closure of previous sessions has not yet been confirmed.','Назначение туннеля сохранено. Завершение прежних сеансов пока не подтверждено.','Tunel belligi ýatda saklandy. Öňki sessiýalaryň ýapylandygy entek tassyklanmady.'],
  tunnel_changed: ['Liste değişti. Pencereyi kapatıp yenile ve tekrar dene.','The list changed. Close, refresh and try again.','Список изменился. Закройте окно, обновите список и повторите.','Sanaw üýtgedi. Penjiräni ýapyp, sanawy täzeläň we gaýtadan synanyşyň.'],
  tunnel_unavailable: ['Tünel henüz hazır değil.','Tunnel is not ready yet.','Туннель ещё не готов.','Tunel entek taýýar däl.'],
  tunnel_in_use: ['Önce müşterileri taşı ve tünel kısıtlamasını kaldır.','Move customers and remove the restriction first.','Сначала перенесите клиентов и снимите ограничение.','Ilki müşderileri geçiriň we çäklendirmäni aýryň.'],
  tunnel_required: ['Yeni müşteri için bir tünel seç.','Select a tunnel for the new customer.','Выберите туннель для нового клиента.','Täze müşderi üçin tunel saýlaň.'],
  tunnel_hook: ['VPN giriş denetimi etkin değil. Ana sunucunun bağlantı ayarlarını kontrol et.','VPN admission checks are off. Check the main server configuration.','Проверка входа VPN отключена. Проверьте настройки основного сервера.','VPN giriş barlagy işjeň däl. Esasy serweriň sazlamalaryny barlaň.'],
  tunnel_update_nodes: ['Önce eski VPN node’larını güncelle ve eşitle.','Update and sync the older VPN nodes first.','Сначала обновите и синхронизируйте устаревшие VPN-узлы.','Ilki köne VPN düwünlerini täzeläň we sinhronlaň.'],
  tunnel_invalid: ['Tünel ve müşteri seçimini kontrol et.','Check the tunnel and customer selection.','Проверьте выбор туннеля и клиентов.','Tunel we müşderi saýlawyňyzy barlaň.'],
  tunnel_sessions: ['Açık bağlantılar doğrulanamadı. Listeyi yenileyip tekrar dene.','Active sessions could not be verified. Refresh and retry.','Не удалось проверить активные сеансы. Обновите список и повторите.','Açyk birikmeleri barlap bolmady. Sanawy täzeläp gaýtadan synanyşyň.'],
  nodeUsagePending: ['Node trafik eşitlemesi bekleniyor. Eski bir sürüm kullanıyorsan node’u güncelle.', 'Waiting for node traffic to sync. Update the node if it runs an older version.', 'Ожидание синхронизации трафика узла. Обновите узел, если используется старая версия.', 'Node traffiginiň deňleşdirilmegine garaşylýar. Köne wersiýa ulanylýan bolsa, node serwerini täzeläň.'],
  gatewayRename: ['Gateway domainini değiştir', 'Change gateway domain', 'Сменить домен шлюза', 'Gateway domenini üýtget'],
  gatewayRenameHint: ['Yeni domaini önce aynı gateway IP adresine yönlendir. DNS ve TLS doğrulanana kadar mevcut adres yayımlanır. Sertifika kurulumu VPN bağlantılarını kesebilir.', 'Point the new domain to the same gateway IP first. The current address stays published until DNS and TLS pass. Certificate installation may interrupt VPN sessions.', 'Сначала направьте новый домен на тот же IP шлюза. До проверки DNS и TLS сохраняется прежний адрес. Установка сертификата может прервать VPN-сеансы.', 'Täze domeni ilki şol gateway IP salgysyna ugrukdyryň. DNS we TLS barlanýança öňki salgy ulanylýar. Sertifikat gurnalan wagty VPN birikmeleri kesilip biler.'],
  gatewayUndo: ['Değişikliği iptal et', 'Cancel domain change', 'Отменить смену домена', 'Domen çalşygyny ýatyr'],
  gatewayUndoHint: ['{name} kullanılmaya devam edilsin mi?', 'Keep using {name}?', 'Продолжить использовать {name}?', '{name} ulanylmagyny dowam etmelimi?'],
  missingPasswordHint: ['Bu hesabı açmadan önce Şifre menüsünden yeni bir VPN şifresi belirle.', 'Set a VPN password from the Password menu before enabling this account.', 'Задайте пароль VPN в меню «Пароль» перед включением аккаунта.', 'Hasaby işe girizmezden öň Parol bölüminde täze VPN parolyny belläň.'],
  customerPages: ['Müşteri sayfaları', 'Customer pages', 'Страницы клиентов', 'Müşderi sahypalary'],
  updateProgress: ['Güncelleme ilerlemesi', 'Update progress', 'Ход обновления', 'Täzelenmäniň gidişi'],
  deleteConsequences: ['Profil bağlantısı geçersiz olacak. Cihaz ve trafik kayıtları silinecek.', 'The profile link will stop working. Device and traffic records will be erased.', 'Ссылка на профиль перестанет действовать. История устройств и трафика будет удалена.', 'Profil baglanyşygy güýjüni ýitirer. Enjam we trafik ýazgylary pozular.'],
  deleteRefresh: ['Hesap doğrulanamadı. Müşteri listesini yenileyip tekrar dene.', 'Could not verify the account. Refresh the customer list and try again.', 'Не удалось проверить аккаунт. Обновите список клиентов и повторите попытку.', 'Hasaby barlap bolmady. Müşderileriň sanawyny täzeläp, gaýtadan synanyşyň.'],
  sessionIndex: ['Oturum {n}', 'Session {n}', 'Сеанс {n}', '{n}-nji sessiýa'],
  customerFilter: ['Müşterileri filtrele','Filter customers','Фильтр клиентов','Müşderileri süz'],
  expiryToday: ['Bugün bitecekler','Expiring today','Истекают сегодня','Şu gün möhleti dolýanlar'],
  expiryThree: ['3 gün içinde bitecekler','Expiring within 3 days','Истекают за 3 дня','3 günüň içinde möhleti dolýanlar'],
  expirySeven: ['7 gün içinde bitecekler','Expiring within 7 days','Истекают за 7 дней','7 günüň içinde möhleti dolýanlar'],
  renewMonth: ['+30 gün uzat','Extend by 30 days','Продлить на 30 дней','30 gün uzalt'],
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
  ocservRestarts: ['Otomatik ocserv yeniden başlatmaları', 'Automatic ocserv restarts', 'Автоматические перезапуски ocserv', 'ocserv-iň awtomatik gaýtadan başladylyşy'],
  udpForwarding: ['VPN UDP yönlendirme/NAT kuralları', 'VPN UDP forwarding/NAT rules', 'Правила пересылки/NAT для UDP VPN', 'VPN UDP ugradyş/NAT düzgünleri'],
  udpFirewall: ['Sunucu güvenlik duvarında UDP 443', 'UDP 443 in server firewall', 'UDP 443 в брандмауэре сервера', 'Serwer gorag diwarynda UDP 443'],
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
  telegramBackupTitle: ['Telegram yedekleme ve geri yükleme', 'Telegram backup and restore', 'Резервное копирование и восстановление Telegram', 'Telegram ätiýaçlyk nusgasy we dikeltmek'],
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
const adguardWords = {
  aghUpgradeHint: ["İki sunucuda da kendi güncelleme komutunu çalıştırın. Eşleştirme ve kişisel filtreler korunur.", "Run each server’s update command there. Pairings and custom filters are preserved.", "На каждом сервере выполните его команду обновления. Привязка и свои фильтры сохранятся.", "Her serwerde degişli täzeleme buýrugyny işlediň. Baglanyşyk we öz süzgüçleriňiz saklanar."],
  aghLegacy: ["DNS ajanını güncelleyin", "Update DNS agent", "Обновите агент DNS", "DNS agentini täzeläň"],
  aghUpgrade: ["Güncelleme komutunu kopyala", "Copy update command", "Копировать команду обновления", "Täzeleme buýrugyny göçür"],
  aghNewHint: ["Yalnız yeni kurulumda, tünel açıldıktan sonra komutları sırayla ilgili sunucuda çalıştırın. Mevcut Tiran filtresi için bu adımı atlayın.", "For new installations only, run these commands in order on the indicated servers after enabling the tunnel. Skip if Tiran is already configured.", "Только при первой установке включите туннель и выполните команды по порядку на указанных серверах. Пропустите, если Tiran уже настроен.", "Diňe ilkinji gurnamada tuneli açyp, görkezilen serwerlerde buýruklary yzygiderli işlediň. Tiran eýýäm sazlanan bolsa, bu ädimi geçiň."],
  aghNew: ["İlk kurulum · Özel filtreyi bağla", "First setup · Connect the private filter", "Первая установка · Подключить фильтр", "Ilkinji gurnama · Hususy süzgüji birikdir"],
  aghPublicHint: ["Genel AdGuard DNS kendi filtrelerini kullanır. Kaydederseniz VPN’in genel DNS’i değişir. Kişisel kurallarınız için aşağıdaki AdGuard Home bölümünü kullanın.", "Public AdGuard DNS uses its own filters. Saving changes the VPN-wide DNS. For your own rules use AdGuard Home below.", "Публичный AdGuard DNS использует свои фильтры. Сохранение изменит DNS всего VPN. Для своих правил откройте AdGuard Home ниже.", "Umumy AdGuard DNS öz süzgüçlerini ulanýar. Ýatda saklasaňyz, VPN-iň umumy DNS-i üýtgär. Öz düzgünleriňiz üçin aşakdaky AdGuard Home bölümini ulanyň."],
  aghPublic: ["AdGuard DNS adreslerini doldur", "Fill in AdGuard DNS addresses", "Подставить адреса AdGuard DNS", "AdGuard DNS salgylaryny doldur"],
  ytTitle: ["AdGuard Home · Özel DNS", "AdGuard Home · Private DNS", "AdGuard Home · Частный DNS", "AdGuard Home · Hususy DNS"],
  ytExit: ["Özel DNS tüneli", "Private DNS tunnel", "Частный DNS-туннель", "Hususy DNS tuneli"],
  ytIntro: ["Seçili hesapların standart IPv4 DNS sorguları WireGuard ile AdGuard Home’a gider. İnternet trafiği mevcut VPN’den çıkar. Filtreye ulaşılamazsa normal DNS kullanılır.", "Standard IPv4 DNS requests from selected accounts go to AdGuard Home over WireGuard. Web traffic stays on the current VPN. Regular DNS takes over if the filter is unreachable.", "Обычные DNS-запросы IPv4 выбранных клиентов идут в AdGuard Home через WireGuard. Трафик остаётся на VPN. При сбое используется обычный DNS.", "Saýlanan hasaplaryň adaty IPv4 DNS soraglary WireGuard arkaly AdGuard Home-a gidýär. Internet trafigi häzirki VPN-den çykýar. Süzgüç elýeterli bolmasa, adaty DNS ulanylýar."],
  ytLocation: ["DNS sunucusu", "DNS server", "DNS-сервер", "DNS serweri"],
  ytAdd: ["DNS sunucusu ekle", "Add DNS server", "Добавить DNS-сервер", "DNS serwerini goş"],
  ytPublic: ['Genel IPv4 adresi','Public IPv4 address','Внешний IPv4-адрес','Daşarky IPv4 salgysy'],
  ytPort: ['WireGuard UDP portu','WireGuard UDP port','UDP-порт WireGuard','WireGuard UDP porty'],
  ytPortHint: [
    'Boş bir port seçin. Sağlayıcı güvenlik duvarında bu porta yalnız seçtiğiniz VPN sunucularından izin verin.',
    'Choose a free port. In the provider firewall, allow only the selected VPN servers to reach it.',
    'Выберите свободный порт. В сетевом экране провайдера разрешите доступ к нему только с выбранных VPN-серверов.',
    'Boş port saýlaň. Hyzmat üpjün edijiniň gorag diwarynda bu porta diňe saýlanan VPN serwerlerinden rugsat beriň.'
  ],
  ytSetup: ['Kurulum komutu','Setup command','Команда установки','Gurnama buýrugy'],
  ytRePair: ['Yeniden eşleştir','Pair again','Связать заново','Gaýtadan bagla'],
  ytRePairHelp: [
    '{server} için yeni bağlantı kurulduğunda eski kurulumun erişimi sona erer.',
    'The old installation loses access after {server} connects with the new code.',
    'Старая установка потеряет доступ после подключения {server} с новым кодом.',
    '{server} täze kod bilen birigenden soň öňki gurnamanyň ygtyýary bes ediler.'
  ],
  ytCommand: ['1. Komutu bu sunucuda root olarak çalıştırın.','1. Run this command as root on this server.','1. Выполните команду от имени root на этом сервере.','1. Bu buýrugy şu serwerde root hökmünde işlediň.'],
  ytCopyCommand: ['Komutu kopyala','Copy command','Скопировать команду','Buýrugy göçür'],
  ytCode: ['2. Terminal istediğinde tek kullanımlık kodu girin.','2. Enter this single-use code when prompted.','2. Введите одноразовый код по запросу терминала.','2. Terminal soranda bir gezeklik kody giriziň.'],
  ytCopyCode: ['Kodu kopyala','Copy code','Скопировать код','Kody göçür'],
  ytExpiry: ['Kod {time} saatine kadar geçerli. Bu pencere kapanınca kod gizlenir.','Valid until {time}. Closing this window hides the code.','Код действует до {time}. После закрытия окна код исчезнет.','Kod {time} çenli güýjünde. Penjire ýapylanda kod gizlener.'],
  ytCodeExpired: ['Kodun süresi doldu. Yeni bir komut oluşturun.','Code expired. Request a new setup command.','Срок кода истёк. Создайте команду повторно.','Koduň wagty gutardy. Täze buýruk dörediň.'],
  ytCopied: ['Kopyalandı.','Copied.','Скопировано.','Göçürildi.'],
  ytDirection: ["Özel DNS · {state}", "Private DNS · {state}", "Частный DNS · {state}", "Hususy DNS · {state}"],
  ytStart: ["Özel DNS’i aç", "Enable private DNS", "Включить частный DNS", "Hususy DNS-i aç"],
  ytStop: ["Özel DNS’i kapat", "Disable private DNS", "Отключить частный DNS", "Hususy DNS-i öçür"],
  ytStartHelp: ["{name} filtresini yalnız şu hesaplar için açın.", "Enable the {name} filter only for these accounts.", "Включить фильтр {name} только для этих клиентов.", "{name} süzgüjini diňe şu hasaplar üçin açyň."],
  ytSetupHint: ["DNS ve VPN sunucularını kaydedin. Her sunucuda kendi kurulum komutunu çalıştırın.", "Save the DNS and VPN servers. Run each server’s setup command there.", "Сохраните DNS- и VPN-серверы. Выполните команду установки на каждом сервере.", "DNS we VPN serwerlerini ýatda saklaň. Her serwerde degişli gurnama buýrugyny işlediň."],
  ytTestHint: ['İlk denemede tek bir hesap seçin ve kaydedin.','Choose and save one account for the first test.','Для первой проверки выберите и сохраните один аккаунт.','Ilkinji synag üçin bir hasap saýlap, ýatda saklaň.'],
  ytSavedSummary: ['Seçili hesaplar · {users}','Selected accounts · {users}','Выбранные клиенты · {users}','Saýlanan hasaplar · {users}'],
  ytTested: ["Önce tek hesapla cihazda filtreyi ve normal DNS’e dönüşü denedim.", "I tested filtering and DNS fallback with one account on a device.", "Я проверил фильтр и резервный DNS на устройстве с одной учётной записью.", "Ilki bir hasap bilen enjamda süzgüji we adaty DNS-e gaýdyp gelmegi synadym."],
  ytSourceTitle: ["VPN sunucusu", "VPN server", "VPN-сервер", "VPN serweri"],
  ytMain: ['Ana sunucu','Main server','Основной сервер','Esasy serwer'],
  ytSourceHelp: ["Özel DNS için oturumları yöneten bir VPN sunucusunu seçin ve genel IPv4 adresini girin.", "Select one VPN server handling the sessions and enter its public IPv4 address.", "Выберите один VPN-сервер и укажите его внешний адрес IPv4.", "Bir VPN serwerini saýlaň we daşarky IPv4 salgysyny giriziň."],
  ytAssigned: ['{name} çıkışına atanmış','Assigned to {name}','Закреплён за выходом {name}','{name} çykyşyna bellenen'],
  ytPairLoss: [
    'Kaldırılan veya adresi değişen sunucuların eşleşmesi silinecek. Bunları tekrar kullanmak için yeniden eşleştirin.',
    'Removing a server or changing its address revokes its pairing. Pair it again to use it later.',
    'При удалении сервера или смене его адреса привязка будет удалена. Для повторного использования свяжите сервер заново.',
    'Serwer aýrylsa ýa-da salgysy üýtgese, onuň baglanyşygy pozular. Gaýtadan ulanmak üçin ony täzeden baglaň.'
  ],
  ytPaired: ['Eşleşti · Kapalı','Paired · Off','Связан · Выкл.','Baglandy · Öçük'],
  ytAudience: ["Filtrelenecek hesaplar", "Accounts to filter", "Клиенты для фильтрации", "Süzgüç ulanyljak hasaplar"],
  ytUserHelp: ['Yalnız seçtiğiniz hesaplar etkilenir. En fazla 32 hesap seçin.','Only selected accounts are affected. Choose up to 32.','Изменения затронут только выбранные аккаунты. Можно выбрать до 32.','Diňe saýlanan hasaplar üýtgär. 32 hasaba çenli saýlaň.'],
  ytCount: ['Seçilen hesap · {count} / 32','Selected accounts · {count} / 32','Выбрано аккаунтов · {count} / 32','Saýlanan hasaplar · {count} / 32'],
  ytMore: ['İlk 50 sonuç gösteriliyor. Aramayı daraltın.','Showing the first 50 results. Refine the search.','Показаны первые 50 результатов. Уточните поиск.','Ilkinji 50 netije görkezilýär. Gözlegi daraldyň.'],
  ytNone: ['Hesap bulunamadı.','No accounts found.','Аккаунты не найдены.','Hasap tapylmady.'],
  ytSave: ['Seçimi kaydet','Save selection','Сохранить выбор','Saýlawy ýatda sakla'],
  ytSaved: ["Seçim kaydedildi. Özel DNS kapalı.", "Selection saved. Private DNS is off.", "Выбор сохранён. Частный DNS выключен.", "Saýlaw ýatda saklandy. Hususy DNS öçük."],
  ytDirty: ['Devam etmek için seçimi kaydedin veya vazgeçin.','Save or cancel your changes to continue.','Для продолжения сохраните или отмените изменения.','Dowam etmek üçin saýlawy ýatda saklaň ýa-da ýatyryň.'],
  ytLocked: ["Seçimi değiştirmek için önce özel DNS’i kapatın.", "Disable private DNS to edit the selection.", "Чтобы изменить выбор, отключите частный DNS.", "Saýlawy üýtgetmek üçin hususy DNS-i öçüriň."],
  ytManageRemoval: ["Kurulumu veya kaydı kaldır", "Remove installation or record", "Удалить установку или запись", "Gurnamany ýa-da ýazgyny aýyr"],
  ytUninstall: ["Önce özel DNS’i kapatın. Bu komut ilgili sunucuda yalnız tünel ajanını ve anahtarlarını siler. Filtre verileri ayrı saklanır.", "Disable private DNS first. This command deletes the local tunnel agent and its keys. Filter data is stored separately.", "Отключите частный DNS. Команда удаляет агент туннеля и ключи на этом сервере. Данные фильтра хранятся отдельно.", "Ilki hususy DNS-i öçüriň. Bu buýruk serwerdäki tunel agentini we açarlaryny pozýar. Süzgüç maglumatlary aýratyn saklanýar."],
  ytCopyRemove: ['Kaldırma komutunu kopyala','Copy uninstall command','Скопировать команду удаления','Aýyrmak buýrugyny göçür'],
  ytRemove: ['Panelden kaldır','Remove from panel','Удалить из панели','Panelden aýyr'],
  ytRemoveConfirm: [
    '{name} çıkışının panel kaydı ve eşleşmeleri silinecek. Sunuculardaki yazılım ayrıca kaldırılır.',
    'The {name} exit and its pairings will be deleted from the panel. Uninstall the software separately on each server.',
    'Запись выхода {name} и привязки будут удалены из панели. Программу нужно удалить отдельно на каждом сервере.',
    '{name} çykyşynyň ýazgysy we baglanyşyklary panelden pozular. Programma her serwerden aýratyn aýrylýar.'
  ],
  ytLimits: ["Akıllı DNS açıksa mevcut kurallar korunur. Şifreli DNS ve IPv6 sorguları filtreyi atlayabilir. Özel kurallarınızı AdGuard Home’da yönetin.", "Smart DNS rules take priority. Encrypted DNS and IPv6 may bypass filtering. Manage rules in AdGuard Home.", "Правила умного DNS имеют приоритет. Зашифрованный DNS и IPv6 могут обходить фильтр. Управляйте правилами в AdGuard Home.", "Akylly DNS düzgünleri ileri tutulýar. Şifrlenen DNS we IPv6 süzgüçden geçmän biler. Düzgünleri AdGuard Home-da dolandyryň."],
  ytToday: ['Bugün (UTC)','Today (UTC)','Сегодня (UTC)','Şu gün (UTC)'],
  ytMonth: ['Bu ay (UTC)','This month (UTC)','Этот месяц (UTC)','Şu aý (UTC)'],
  ytSessions: ['Oturum','Sessions','Сеансы','Birikmeler'],
  ytSeen: ['Son bildirim · {time}','Last report · {time}','Последний отчёт · {time}','Soňky hasabat · {time}'],
  ytPending: ['Kurulum bekliyor','Setup pending','Ожидает установки','Gurnama garaşýar'],
  ytReady: ["Tünel hazır", "Tunnel ready", "Туннель готов", "Tunel taýýar"],
  ytWaiting: ['Bağlantı bekleniyor','Waiting for link','Ожидает подключения','Birikmä garaşýar'],
  ytFallback: ["Normal DNS kullanılıyor", "Using regular DNS", "Используется обычный DNS", "Adaty DNS ulanylýar"],
  ytFault: ['Bağlantı hatası','Connection error','Ошибка подключения','Birikme ýalňyşlygy'],
  ytStale: ['Ayarlar değişti. Güncel ayarları almak için Yenile’ye basın.','Settings changed. Refresh to load current settings.','Настройки изменились. Нажмите «Обновить».','Sazlamalar üýtgedi. Täzelerini almak üçin täzeläň.'],
  ytDiscard: ['Kaydedilmemiş değişiklikler silinecek.','Unsaved changes will be discarded.','Несохранённые изменения будут потеряны.','Ýatda saklanmadyk üýtgeşmeler ýiter.'],
  ytUnavailable: ['Güncel bağlantı bilgisi alınamadı. Yeniden deneyin.','Current link status is unavailable. Try again.','Не удалось получить состояние подключения. Попробуйте ещё раз.','Täze baglanyşyk maglumatyny alyp bolmady. Täzeden synanyşyň.'],
};

for (const [index, code] of ['tr', 'en', 'ru', 'tk'].entries()) {
  words[code] ||= {};
  for (const [key, translations] of Object.entries(adguardWords)) words[code][key] = translations[index];
  for (const [key, translations] of Object.entries(tunnelDiagnosticWords)) words[code][key] = translations[index];
}
let nodeRouting = null;
let tunnelMetrics = new Map();
let previousCards = '';
let keyBusy = false;
let nodeRequest = null;
let nodeMutation = false;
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
  const theme = document.body.dataset.theme;
  $('#theme-toggle').querySelector('span').textContent = theme === 'dark' ? t('lightTheme') : t('darkTheme');
  if (cachedState) renderState(cachedState);
  if (cachedSnapshots) renderSnapshots(cachedSnapshots);
  renderRefreshMenu();
  labelPresenceButtons();
  renderUpdate();
  renderDiagnostics();
  renderDiagnosticTargets();
  renderNodes();
  renderTunnel();
  ytPanel.translate();
}

const toast = (message, error = false) => {
  const el = $('#toast');
  el.textContent = message;
  el.classList.toggle('error', error);
  el.classList.add('show');
  clearTimeout(el.hideTimer);
  el.hideTimer = setTimeout(() => el.classList.remove('show'), 3500);
};

async function api(path, method = 'GET', body) {
  const response = await fetch(path, {
    method, cache: 'no-store',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const data = await response.json().catch(() => ({ error: 'Unexpected server response.' }));
  if (response.status === 400 && data.code === 'invalid_csrf') { location.reload(); throw new Error(t('sessionRefreshed')); }
  if (response.status === 401) { location.href = '/login'; throw new Error(data.error || 'Session expired.'); }
  if (!response.ok && data.code === 'customer_changed') throw new Error(t('deleteRefresh'));
  if (!response.ok && path === '/api/youtube') throw Object.assign(new Error(data.error || t('ytUnavailable')), {status:response.status});
  const reason = data.code || data.error;
  if (!response.ok && typeof reason === 'string' && reason.startsWith('tunnel_') && Object.hasOwn(tunnelDiagnosticWords, reason)) {
    throw Object.assign(new Error(t(reason)), {code:reason});
  }
  if (!response.ok) throw new Error(data.code === 'subscription_not_configured' ? t('subscriptionRequired') : data.error || 'Request failed.');
  return data;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;' }[char]));
}

const customerActionIcons = {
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
};

function customerActionIcon(action) {
  return `<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${customerActionIcons[action] || ''}</svg>`;
}

function dateText(value, options = { dateStyle: 'medium' }) {
  if (!value) return t('unlimitedDate');
  const date = new Date(value * 1000);
  return Number.isNaN(date.getTime()) ? t('unknown') : date.toLocaleString(locale(), options);
}

const eventLabels = {
  'Tünel müşteri listesi güncellendi':'tunnelListSaved', 'Müşterinin VPN tüneli değiştirildi':'tunnelMoved',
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

function renderEvents(events = []) {
  const box = $('#activity-list');
  const expanded = Boolean(box.querySelector('.history-more[open]'));
  if (!events.length) { box.innerHTML = `<p class="muted">${escapeHtml(t('noActivity'))}</p>`; return; }
  box.innerHTML = compactHistory(events.map((event) => {
    const label = t(eventLabels[event.action] || '') || event.action;
    return `<article class="activity-item"><span class="activity-mark"></span><div><b>${escapeHtml(label)}</b><p>${escapeHtml(event.detail || t('done'))}</p></div><time>${escapeHtml(dateText(event.created_at, { dateStyle:'medium', timeStyle:'short' }))}</time></article>`;
  }), expanded);
}

let telemetry = null;
let rateSources = new Map();
let trafficMeasurement = null;
let serverOffset = 0;

function customerAccountStatus(user, now = Date.now() / 1000 + serverOffset) {
  const status = user.status || 'active';
  return status === 'active' && user.expires_at != null && Number(user.expires_at) > 0 && Number(user.expires_at) <= now
    ? 'expired' : status;
}

function remainingTime(user) {
  if (!user.expires_at) return t('unlimitedDate');
  const seconds = Math.max(0, user.expires_at - (Date.now() / 1000 + serverOffset));
  if (!seconds) return t('expired');
  const formatter = new Intl.NumberFormat(locale());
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
  return `${new Intl.NumberFormat(locale(), { maximumFractionDigits:unit ? 2 : 0 }).format(amount)} ${units[unit]}`;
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
  if (!telemetry?.available) return 'unknown';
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

function visibleCustomers(users, now = new Date()) {
  const query = $('#customer-search').value.trim().toLowerCase();
  const filter = $('#customer-filter').value;
  const tunnel = $('#tunnel-filter').value;
  const days = {expiry1:1, expiry3:3, expiry7:7}[filter];
  const end = new Date(now);
  end.setHours(0, 0, 0, 0);
  end.setDate(end.getDate() + (days || 0));
  return users.filter(user => {
    if (!user.username.toLowerCase().includes(query)) return false;
    if (tunnel && (user.tunnel || '*') !== tunnel) return false;
    if (days) return user.expires_at * 1000 > now.getTime() && user.expires_at * 1000 < end.getTime();
    if (filter === 'expired') return customerAccountStatus(user) === 'expired';
    return filter === 'all' || connectionFor(user) === filter;
  }).sort((a, b) => (days ? a.expires_at - b.expires_at : (Number(b.created_at) || 0) - (Number(a.created_at) || 0))
    || a.username.localeCompare(b.username, locale()));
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
function currentCustomerPage(users) {
  const result = paginateCustomers(visibleCustomers(users),customerPage,customerPageSize);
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
function renderUsers(users = []) {
  $('#user-count').textContent = users.length;
  const list = $('#users-body');
  const info = currentCustomerPage(users);
  const visible = info.rows;
  renderCustomerPager(info);
  const expanded = new Set([...list.querySelectorAll('details[open]')].map(node => node.dataset.user));
  if (!visible.length) {
    list.innerHTML = `<p class="customer-empty muted">${escapeHtml(t(users.length ? 'noMatchingCustomers' : 'noCustomers'))}</p>`;
  } else {
    const label = key => escapeHtml(t(key));
    list.innerHTML = visible.map(user => {
      const name = escapeHtml(user.username);
      const status = customerAccountStatus(user);
      const expiry = Number(user.expires_at) || '';
      const actionButton = (action, key, attrs = '', menu = false) => {
        const kind = menu ? 'menu-item' : 'icon';
        return `<button class="button ghost customer-action-${kind} ${action === 'delete' ? 'danger' : ''}" type="button" data-action="${action}" data-user="${name}" title="${label(key)}" aria-label="${label(key)}" ${attrs}>${customerActionIcon(action)}${menu ? `<span>${label(key)}</span>` : `<span class="sr-only">${label(key)}</span>`}</button>`;
      };
      return `<details class="customer-detail" data-user="${name}" data-account-status="${escapeHtml(status)}" ${expanded.has(user.username) ? 'open' : ''}>
          <summary class="customer-summary">
            <span class="customer-identity"><i class="customer-dot" aria-hidden="true"></i><span><strong title="${name}">${name}</strong>${status === 'disabled' ? `<small class="customer-paused"><span aria-hidden="true">Ⅱ</span> ${label('accountPaused')}</small>` : ''}<small class="customer-device"></small></span></span>
            <span class="connection-state">${status === 'expired' ? `<span class="expiry-status-icon" role="img" aria-label="${label('expired')}" title="${label('expired')}"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg></span>` : ''}</span>
            <span class="traffic-summary"><strong class="traffic-number">—</strong><small class="traffic-rate" hidden></small></span>
            <i class="customer-chevron" aria-hidden="true"></i>
          </summary>
          <div class="customer-expanded">
            <dl class="customer-facts">
              <div><dt>${label('remaining')}</dt><dd><strong class="time-left"></strong>${expiry ? `<small>${escapeHtml(dateText(expiry))}</small><progress class="expiry-meter" aria-label="${label('remaining')}" max="100"></progress>` : ''}</dd></div>
              <div><dt>${label('traffic')}</dt><dd class="traffic-detail">—</dd></div>
              <div class="customer-speed" hidden><dt>${label('liveSpeed')}</dt><dd><span class="speed-download"></span><span class="speed-upload" hidden></span><small class="speed-window" hidden></small></dd></div>
              <div><dt>${label('accountState')}</dt><dd>${label(status)} · <span class="device-count"></span><small class="session-transport" hidden></small></dd></div>
              <div><dt>${label('lastDisconnect')}</dt><dd><time class="last-disconnect"></time></dd></div>
              <div><dt>${label('lastConnect')}</dt><dd><time class="last-connect"></time></dd></div>
              ${user.tunnel ? `<div><dt>${label('customerTunnel')}</dt><dd>${escapeHtml(user.tunnel_domain || user.tunnel)}</dd></div>` : ''}
            </dl>
            ${status === 'active' && user.setup_url && user.setup_password_saved === false ? `<p class="customer-setup-note muted">${label('setupPasswordMissing')}</p>` : ''}
            ${user.password_missing ? `<p class="customer-setup-note muted">${label('missingPasswordHint')}</p>` : ''}
            <div class="customer-actions">
              ${status === 'active' && user.setup_url ? actionButton('copy-setup', 'personalSetup', `data-url="${escapeHtml(user.setup_url)}"`) : ''}
              ${status === 'active' && user.setup_url ? actionButton('qr', 'profileQr', `data-url="${escapeHtml(user.setup_url)}"`) : ''}
              ${actionButton('clients', 'clientHistory')}
              ${actionButton('expiry', 'term', `data-expires="${expiry}"`)}
              ${expiry && $('#customer-filter').value.startsWith('expiry') ? `<button type="button" class="button ghost" data-action="renew-month" data-user="${name}" data-expires="${expiry}">${label('renewMonth')}</button>` : ''}
              <div class="customer-more-wrap">
                <button class="button ghost customer-action-icon" type="button" data-menu-toggle="${name}" aria-label="${label('moreActions')}" title="${label('moreActions')}" aria-expanded="false" aria-haspopup="true">${customerActionIcon('more')}<span class="sr-only">${label('moreActions')}</span></button>
                <div class="customer-more-menu" data-menu-for="${name}" role="group" aria-label="${label('moreActions')}" hidden>
                  ${actionButton('limit', 'deviceLimitAction', `data-limit="${Number(user.max_same_clients) || 1}"`, true)}
                  ${user.tunnel || managedTunnels().length ? actionButton('tunnel', 'customerTunnel', '', true) : ''}
                  ${actionButton('password', 'password', '', true)}
                  <button type="button" class="button ghost customer-account-switch" role="switch" ${user.password_missing && status === 'disabled' ? 'disabled' : ''} aria-checked="${status === 'active'}" aria-label="${label('accountSwitch')}" data-action="account-switch" data-user="${name}" data-status="${escapeHtml(status)}" data-expires="${expiry}"><span class="account-switch-copy"><strong>${label('accountSwitch')}</strong><small>${label(status === 'disabled' ? 'accountPaused' : status)}</small></span><i class="account-switch-track" aria-hidden="true"></i></button>
                  ${actionButton('delete', 'delete', '', true)}
                </div>
              </div>
            </div>
          </div>
        </details>`;
    }).join('');
  }
  paintCustomers(users);
}

function showTimestamp(element, epoch) {
  const date = new Date(Number(epoch) * 1000);
  if (!epoch || Number.isNaN(date.getTime())) {
    element.textContent = t('noSessionRecord');
    element.removeAttribute('datetime');
    return;
  }
  const format = { dateStyle:'medium', timeStyle:'short' };
  element.dateTime = date.toISOString();
  element.textContent = date.toLocaleString(locale(), format);
}

function reportedDevices(data, user) {
  const known = device => device && (device.model || device.platform || device.agent);
  const devices = (data?.devices || []).filter(known);
  const online = Boolean(data?.sessions);
  if (!online && !devices.length && known(data?.last_device)) devices.push(data.last_device);
  const first = devices.find(device => device.model) || devices[0];
  const lastModel = online && !first?.model ? data?.last_device?.model : '';
  const remembered = lastModel ? fill('lastReportedModel', { model:lastModel }) : '';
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
  const details = devices.map((device, index) => {
    const title = device.model || fallback(device);
    const rest = [
      online && devices.length > 1 && fill('sessionIndex', {n:index + 1}),
      device.platform !== title && device.platform, device.agent,
    ].filter(Boolean).join(' · ');
    return { title, rest };
  });
  if (setupModel) details.push({title:setupModel,rest:t('deviceModelFromSetup')});
  if (remembered) details.push({title:remembered,rest:''});
  return { summary, details, showSetup, suggestSetup:needsSetup && !setupModel && Boolean(user.setup_url) };
}
function paintDevices(row, data, user) {
  const summary = row.querySelector('.customer-device');
  const report = reportedDevices(data,user);
  summary.classList.toggle('from-setup', report.showSetup);
  summary.textContent = report.summary;
  summary.title = report.summary;
}

function paintDashboard(users, speedFormat) {
  const now = Date.now() / 1000 + serverOffset;
  const options = new Intl.NumberFormat(locale());
  const active = users.filter(user => customerAccountStatus(user, now) === 'active').length;
  const online = users.filter(user => connectionFor(user) === 'online');
  const sessions = online.reduce((sum,user) => sum + (telemetryFor(user)?.sessions || 0),0);
  $('#metric-active').textContent = `${options.format(active)} / ${options.format(users.length)}`;
  const partial = telemetry?.coverage_complete === false ? '≥ ' : '';
  $('#metric-online').textContent = telemetry?.available ? `${partial}${options.format(online.length)}` : '—';
  $('#metric-sessions').textContent = telemetry?.available ? fill('sessionsCount', { count:`${partial}${options.format(sessions)}` }) : t('telemetryUnavailable');
  $('#metric-keys').textContent = options.format(users.filter(user => user.profile_token || user.profile_url).length);
  const totalRate = trafficMeasurement?.total;
  $('#metric-key-rates').hidden = !totalRate;
  let rateStatus = trafficMeasurement?.status ? t(trafficMeasurement.status) : '—';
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
  const usage = Object.values(telemetry?.users || {});
  const measured = telemetry && (telemetry.available || usage.length);
  const total = usage.reduce((sum,item) => sum + (item.upload || 0) + (item.download || 0),0);
  $('#metric-traffic').textContent = measured ? `${usage.some(item => item.partial) ? '≥ ' : ''}${trafficText(total)}` : '—';
  const live = telemetry?.live_traffic;
  $('#metric-live-traffic').textContent = telemetry?.available && live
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
  $('#metric-cpu').textContent = cpuMeter.hidden ? '—' : new Intl.NumberFormat(locale(), {
    style:'percent', maximumFractionDigits:1
  }).format(cpu.percent / 100);
  const cpuDetails = [];
  if (cpu?.cores) cpuDetails.push(fill('cpuMetricHint', { count:options.format(cpu.cores) }));
  if (cpu?.window_seconds) cpuDetails.push(fill('cpuAverage', { seconds:options.format(cpu.window_seconds) }));
  $('#metric-cpu-cores').textContent = cpuDetails.join(' · ') || '—';
}

function paintCustomers(users) {
  const lookup = new Map(users.map(user => [user.username, user]));
  const speedFormat = new Intl.NumberFormat(locale(), { maximumFractionDigits:2 });
  const rows = [...$('#users-body').querySelectorAll('.customer-detail')];
  if (rows.some(row => lookup.has(row.dataset.user) && row.dataset.accountStatus !== customerAccountStatus(lookup.get(row.dataset.user)))) {
    renderUsers(users);
    return;
  }
  for (const row of rows) {
    const user = lookup.get(row.dataset.user);
    if (!user) continue;
    const state = connectionFor(user);
    const data = telemetryFor(user);
    row.dataset.connection = state;
    if (customerAccountStatus(user) !== 'expired') row.querySelector('.connection-state').textContent = t(state);
    const count = state === 'unknown' ? '—' : data?.sessions || 0;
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
    const hasBytes = Boolean(data || telemetry?.recording && telemetry.coverage_complete !== false && telemetry.available);
    row.querySelector('.traffic-number').textContent = hasBytes
      ? `${data?.partial ? '≥ ' : ''}${trafficText((data?.upload || 0) + (data?.download || 0))}` : '—';
    row.querySelector('.traffic-detail').textContent = hasBytes
      ? `↓ ${trafficText(data?.download)} · ↑ ${trafficText(data?.upload)}` : '—';
    const rate = state === 'online' ? trafficMeasurement?.users.get(user.username) : null;
    const download = rate ? speedText(rate.download, speedFormat) : '';
    const rateSummary = row.querySelector('.traffic-rate');
    rateSummary.hidden = !rate;
    rateSummary.textContent = rate ? `↓ ${download}` : '';
    rateSummary.title = rate ? `${t('speedDownload')} ${download}` : '';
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
    paintDevices(row, data, user);
  }
  paintDashboard(users, speedFormat);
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
  telemetry = telemetryRequest = trafficMeasurement = null;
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
    const result = await api('/api/telemetry');
    if (revision !== accountRevision) return false;
    trafficMeasurement = fleetTrafficRates(result);
    telemetry = result;
    serverOffset = (result.server_time || Date.now() / 1000) - Date.now() / 1000;
  } catch {
    if (revision !== accountRevision) return false;
    telemetry = null;
    trafficMeasurement = null;
    rateSources.clear();
  }
  finally {
    const users = cachedState?.users || [];
    const inView = [...$('#users-body').querySelectorAll('.customer-detail')].map(row => row.dataset.user);
    const info = currentCustomerPage(users);
    const expected = info.rows.map(user => user.username);
    if (inView.length !== expected.length || inView.some((name, index) => name !== expected[index])) renderUsers(users);
    else { renderCustomerPager(info); paintCustomers(users); }
  }
  return Boolean(telemetry?.available);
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
function renderState(data) {
  const fresh = data !== cachedState;
  if (fresh) resetChangedAccounts(data.users || []);
  cachedState = data;
  const settings = data.settings || {};
  renderTunnelAccess();
  renderUsers(data.users || []);
  renderEvents(data.events || []);
  $('#service-status').textContent = data.service.active === 'active' ? t('active') : data.service.active;
  $('#service-dot').classList.toggle('online', data.service.active === 'active');
  $('#service-since').textContent = data.service.since || t('serviceStartUnknown');
  $('#domain-warning').classList.toggle('hidden', Boolean(settings.domain));
  const authMissing = !settings.auth_file_exists;
  $('#auth-warning').classList.toggle('hidden', !authMissing);
  $('#auth-path').textContent = settings.auth_passwd || 'ocserv';
  $('#dns-input').value = (settings.dns || []).join('\n');
  const routing = settings.dns_routing || {};
  $('#repair-whatsapp-dns').classList.toggle('hidden', Boolean(routing.enabled));
  $('#dns-routing-defaults').value = (routing.default_upstreams || []).join('\n');
  $('#dns-routing-rules').value = JSON.stringify(routing.rules || [], null, 2);
  $('#smart-dns-status').textContent = routing.enabled ? `${t('smartDnsEnabled')} · ${routing.client_dns || ''}` : t('smartDnsDisabled');
  renderBackupSettings(settings.telegram_backup || {}, fresh);
  $('#subscription-base').value = settings.subscription_base_url || '';
  $('#subscription-warning').classList.toggle('hidden', Boolean(settings.subscription_base_url));
  $('#shared-profile').hidden = !data.shared_setup_url;
  $('#primary-host').value = settings.primary_host || settings.domain || '';
  $('#primary-port').value = settings.primary_port || settings.port || 443;
  $('#backup-host').value = settings.backup_host || '';
  $('#backup-port').value = settings.backup_port || settings.port || 443;
  $('#active-endpoint').value = settings.active_endpoint || 'primary';
  $('#active-endpoint').disabled = !settings.backup_host;
  const endpoint = settings.endpoints?.[0];
  const address = $('#node-published-address');
  if (endpoint) {
    const host = endpoint.host.includes(':') ? `[${endpoint.host}]` : endpoint.host;
    const value = Number(endpoint.port) === 443 ? host : `${host}:${endpoint.port}`;
    if (address.textContent !== value) address.textContent = value;
  }
  $('#node-published-endpoint').hidden = !endpoint;
  $('#logs-output').textContent = compactServiceLogs(data.logs) || t('noLogs');
  const summary = data.log_summary;
  $('#log-summary').hidden = !summary?.udp_warnings;
  $('#log-summary').textContent = summary?.udp_warnings ? fill('qualityLogs',{window:summary.window,count:summary.udp_warnings}) : '';
}

async function load({ waitForTelemetry = false } = {}) {
  const refreshButton = $('#refresh');
  refreshButton?.classList.add('is-loading');
  try {
    renderState(await api('/api/state'));
    loadSnapshots();
    const request = refreshTelemetry();
    if (waitForTelemetry) return Boolean(await request);
  } catch (error) {
    toast(error.message, true);
    return null;
  }
  finally { refreshButton?.classList.remove('is-loading'); }
}

let customerSyncRequest = null;
async function syncCustomers({ force = false, reportError = false } = {}) {
  if (customerSyncRequest) return customerSyncRequest;
  if (document.hidden || !cachedState || !['customers','overview','nodes'].includes(document.body.dataset.view)) return false;
  if (!force && (document.querySelector('dialog.modal[open]') || $('#users-body').querySelector('.customer-more-menu:not([hidden])'))) return false;
  customerSyncRequest = (async () => {
    try {
      const before = cachedState;
      const result = await api('/api/customers');
      if (before !== cachedState) return false;
      const users = result.users || [];
      if (JSON.stringify(cachedState.users || []) !== JSON.stringify(users)
          || JSON.stringify(cachedState.tunnel_policy) !== JSON.stringify(result.tunnel_policy)) {
        const replaced = resetChangedAccounts(users);
        cachedState.users = users;
        cachedState.tunnel_policy = result.tunnel_policy;
        renderTunnelAccess();
        renderUsers(users);
        if (replaced) await refreshTelemetry();
      }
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
  daysWrap.classList.toggle('hidden', mode !== 'days');
  dateWrap.classList.toggle('hidden', mode !== 'date');
  daysInput.required = mode === 'days';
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
// Each exit has its own saved policy. Only telemetry is refreshed during edits.
const ytPanel = (() => {
  const panel = $('#adguard-home'), picker = $('#yt-select'), editor = $('#yt-edit');
  const create = $('#yt-new'), pair = $('#yt-pair'), tested = $('#yt-tested');
  const search = $('#yt-search'), controls = $('#yt-source-list');
  const visible = () => document.body.dataset.view === 'settings' && panel.open;
  const byId = (id = picker.value) => model?.exits.find(item => item.id === id);
  const title = server => server.id === 'main' ? t('ytMain') : server.name;
  const labels = {ready:'online', waiting:'ytWaiting', error:'ytFault', fallback:'ytFallback', off:'ytPaired', offline:'offline'};
  const users = new Set();
  let model, busy = false, dirty = false, stale = false, polling = false;
  let epoch = 0, expiry, failure = '';

  function warning() {
    const error = $('#yt-error');
    error.textContent = stale ? t('ytStale') : failure;
    error.hidden = !error.textContent;
  }

  function accountList() {
    const needle = search.value.toLowerCase(), matches = [];
    for (const name of model.users) {
      if (name.toLowerCase().includes(needle)) matches.push(name);
      if (matches.length > 50) break;
    }
    const list = $('#yt-user-list');
    list.innerHTML = matches.slice(0, 50).map(name => {
      const safe = escapeHtml(name);
      return '<label class="yt-check"><input type="checkbox" value="' + safe + '"><span>' + safe + '</span></label>';
    }).join('');
    if (!matches.length || matches.length > 50) {
      const msg = document.createElement('p');
      msg.textContent = t(matches.length ? 'ytMore' : 'ytNone');
      list.append(msg);
    }
    chosen();
  }

  function chosen() {
    for (const box of $('#yt-user-list').querySelectorAll('input')) {
      box.checked = users.has(box.value);
      box.disabled = users.size >= 32 && !box.checked;
    }
    $('#yt-count').textContent = fill('ytCount', {count:users.size});
    $('#yt-chosen').replaceChildren(...Array.from(users, name => {
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.textContent = name + ' ×';
      remove.onclick = () => { users.delete(name); chosen(); changed(); };
      return remove;
    }));
  }

  function sourceList(exit, previous) {
    const available = new Map([...model.servers, ...exit.sources].map(item => [item.id, item]));
    const other = new Map(model.exits.filter(x => x.id !== exit.id).flatMap(x => x.sources.map(source => [source.id, x.name])));
    controls.replaceChildren();
    for (const server of available.values()) {
      if (other.has(server.id)) {
        const note = document.createElement('p');
        note.textContent = title(server) + ' · ' + fill('ytAssigned', {name:other.get(server.id)});
        controls.append(note);
        continue;
      }
      const saved = exit.sources.find(source => source.id === server.id);
      const old = previous?.get(server.id);
      const row = document.createElement('div');
      row.className = 'yt-source';
      row.innerHTML = '<label class="yt-check"><input type="checkbox"><span></span></label>' +
        '<label><span></span><input type="text" inputmode="decimal" dir="ltr" spellcheck="false" maxlength="15" required></label>';
      const [check, input] = row.querySelectorAll('input');
      const [name, hint] = row.querySelectorAll('span');
      name.textContent = title(server);
      hint.textContent = t('ytPublic');
      check.value = server.id;
      check.checked = old?.checked ?? Boolean(saved);
      input.value = old?.value ?? saved?.endpoint ?? '';
      input.setAttribute('aria-label', title(server) + ' · ' + t('ytPublic'));
      input.disabled = input.parentElement.hidden = !check.checked;
      check.onchange = () => {
        input.disabled = input.parentElement.hidden = !check.checked;
        changed();
      };
      input.oninput = changed;
      controls.append(row);
    }
  }

  function sources() {
    return Array.from(controls.querySelectorAll('.yt-source'), row => row.querySelectorAll('input'));
  }

  function selectedSources() {
    return sources().filter(([check]) => check.checked).map(([check, input]) => ({
      id:check.value, endpoint:input.value.trim()
    }));
  }

  function changed() {
    const exit = byId();
    const selected = selectedSources();
    dirty = users.size !== exit.users.length || exit.users.some(name => !users.has(name)) ||
      selected.length !== exit.sources.length ||
      selected.some(({id, endpoint}) => !exit.sources.some(server => server.id === id && server.endpoint === endpoint));
    tested.checked = false;
    updateButtons();
  }

  function resetEditor() {
    dirty = false;
    tested.checked = false;
    search.value = '';
    $('#yt-cleanup').open = false;
    const exit = byId();
    $('#yt-detail').hidden = !exit;
    if (!exit) return;
    users.clear();
    exit.users.forEach(name => users.add(name));
    accountList();
    sourceList(exit);
    $('#yt-uninstall').textContent = model.remove_command || '';
  }

  function renderLinks(exit, lost = false) {
    const list = $('#yt-links');
    const format = new Intl.NumberFormat(locale(), {maximumFractionDigits:2});
    const rate = value => Number.isFinite(value) ? speedText(value / 1e6, format) : '—';
    const bytes = value => Number.isFinite(value) ? trafficText(value) : '—';
    const links = [exit, ...exit.sources];
    while (list.children.length > links.length) list.lastChild.remove();
    links.forEach((machine, i) => {
      const stats = machine.stats || {};
      const legacy = machine.paired && !machine.dns_only;
      const label = legacy ? 'aghLegacy' : !machine.paired ? 'ytPending' : lost ? 'ytUnavailable' :
        i === 0 && stats.state === 'ready' ? 'ytReady' : labels[stats.state] || 'ytWaiting';
      const valid = !lost && !legacy && machine.paired && stats.state === 'ready';
      let card = list.children[i];
      if (!card) {
        card = document.createElement('article');
        card.className = 'yt-machine';
        card.innerHTML = '<div class="yt-machine-heading"><div><h3></h3><span dir="ltr"></span></div>' +
          '<strong class="yt-status"></strong><button type="button" class="button ghost"></button></div>' +
          '<dl></dl><p class="yt-seen"></p>';
        list.append(card);
      }
      card.querySelector('h3').textContent = i === 0 ? t('ytLocation') + ' · ' + exit.name : title(machine);
      card.querySelector('span').textContent = machine.endpoint + (i === 0 ? ' · UDP ' + exit.port : '');
      const state = card.querySelector('strong');
      state.textContent = t(label);
      state.dataset.state = valid ? 'ok' : label === 'ytFallback' || label === 'ytFault' ? 'warn' : '';
      const button = card.querySelector('button');
      button.dataset.pair = i === 0 ? 'exit' : machine.id;
      button.dataset.upgrade = legacy ? (i === 0 ? 'exit' : 'source') : '';
      button.textContent = t(legacy ? 'aghUpgrade' : machine.paired ? 'ytRePair' : 'ytSetup');
      card.querySelector('.yt-seen').textContent = stats.seen > 0
        ? fill('ytSeen',{time:new Date(stats.seen * 1000).toLocaleString(locale())}) + (stats.version ? ' · v' + stats.version : '') : '';
      const details = card.querySelector('dl');
      details.hidden = i === 0;
      if (i !== 0) {
        const metrics = [
          ['Ping', valid && Number.isFinite(stats.ping_ms) ? qualityMs(stats.ping_ms) : '—'],
          [t('ytSessions'), valid && Number.isInteger(stats.sessions) ? format.format(stats.sessions) : '—'],
          ['↓ ' + t('speedDownload'), valid ? rate(stats.rx_bps) : '—'],
          ['↑ ' + t('speedUpload'), valid ? rate(stats.tx_bps) : '—'],
          [t('ytToday'), stats.seen > 0 ? bytes(stats.day_bytes) : '—'],
          [t('ytMonth'), stats.seen > 0 ? bytes(stats.month_bytes) : '—']
        ];
        details.innerHTML = metrics.map(([key, value]) =>
          '<div><dt>' + escapeHtml(key) + '</dt><dd>' + escapeHtml(value) + '</dd></div>').join('');
      }
    });
  }

  function updateButtons() {
    warning();
    const exit = byId();
    const locked = stale || busy || Boolean(failure);
    $('#yt-refresh').disabled = busy || polling;
    picker.disabled = locked || dirty;
    $('#yt-add').disabled = locked || dirty || model?.exits.length >= 16;
    if (!exit) return;
    const on = exit.enabled, multiple = exit.users.length > 1;
    const paired = exit.paired && exit.sources.length === 1 && exit.sources.every(source => source.paired);
    const outdated = [exit, ...exit.sources].some(host => host.paired && !host.dns_only);
    const first = exit.users[0];
    const setup = on && exit.users.length === 1 && /^[A-Za-z0-9_-]{1,32}$/.test(first);
    $('#dns-initialize').hidden = !setup;
    $('#agh-source').textContent = setup ? 'sudo /usr/bin/python3 -I /usr/local/lib/userrtm-youtube/tiran-dns.py install -- ' + first : '';
    const toggle = $('#yt-toggle');
    $('#yt-switch-title').textContent = fill('ytDirection', {state:t(on ? 'statusOn':'statusOff')});
    toggle.textContent = t(on ? 'ytStop' : 'ytStart');
    toggle.className = 'button ' + (on ? 'ghost' : 'primary');
    toggle.setAttribute('aria-checked', String(on));
    toggle.disabled = locked || dirty || (!on && (!paired || outdated || !exit.users.length || multiple && !tested.checked));
    $('#yt-test-check').hidden = on || !multiple || dirty;
    tested.disabled = locked || dirty || on;
    $('#yt-next').textContent = outdated ? t('aghUpgradeHint') : !paired ? t('ytSetupHint') : !exit.users.length ? t('ytTestHint') :
      fill('ytSavedSummary', {users:exit.users.join(', ')});
    for (const button of $('#yt-links').querySelectorAll('[data-pair]')) button.disabled = locked || dirty || on;
    $('#yt-sources').disabled = $('#yt-users').disabled = locked || on;
    $('#yt-delete').disabled = locked || on || dirty;
    $('#yt-copy-uninstall').disabled = locked || on || !model.remove_command;
    $('#yt-save').disabled = locked || on || !dirty;
    $('#yt-cancel').hidden = !dirty;
    $('#yt-cancel').disabled = locked;
    $('#yt-editor-hint').textContent = on ? t('ytLocked') : dirty ? t('ytDirty') : '';
    const checked = selectedSources().length;
    for (const [box] of sources()) box.disabled = !box.checked && checked >= 1;
  }

  function present(data, selectId = picker.value, reset = false) {
    if (!data?.revision || ![data.exits, data.servers, data.users].every(Array.isArray)) throw new Error(t('ytUnavailable'));
    const changed = model?.revision !== data.revision;
    if (!reset && changed && (dirty || create.open)) {
      stale = true;
      if (byId()) renderLinks(byId(), true);
      return;
    }
    const refreshUsers = model && !dirty && model.users.join('\n') !== data.users.join('\n');
    model = data;
    stale = false;
    failure = '';
    $('#yt-loading').hidden = true;
    $('#yt-content').hidden = false;
    if (changed || reset) {
      picker.replaceChildren(...data.exits.map(exit => new Option(exit.name + ' · ' + exit.endpoint, exit.id)));
      if (byId(selectId)) picker.value = selectId;
      $('#yt-picker').hidden = !data.exits.length;
      resetEditor();
    } else if (refreshUsers && byId()) accountList();
    if (byId()) renderLinks(byId());
  }

  async function load(force = false) {
    if (!visible() || document.hidden || polling || busy || create.open || (stale && !force)) return;
    if (force && dirty && !await askAction({title:'refresh',message:t('ytDiscard'),confirmLabel:'refresh'})) return;
    const serial = epoch;
    polling = true;
    updateButtons();
    try {
      const data = await api('/api/youtube');
      if (serial === epoch && visible() && !create.open) present(data, picker.value, force);
    } catch {
      if (serial !== epoch || create.open) return;
      failure = t('ytUnavailable');
      $('#yt-loading').hidden = true;
      if (byId()) renderLinks(byId(), true);
    } finally {
      polling = false;
      updateButtons();
    }
  }

  function closePair() {
    clearTimeout(expiry);
    $('#yt-code').value = $('#yt-command').value = '';
    $('#yt-pair-title').textContent = $('#yt-expiry').textContent = $('#yt-copy-feedback').textContent = '';
    if (pair.open) pair.close();
  }

  function openPair(name, setup) {
    closePair();
    $('#yt-pair-title').textContent = name;
    $('#yt-command').value = setup.command;
    $('#yt-code').value = setup.token;
    $('#yt-expiry').textContent = fill('ytExpiry', {time:new Date(setup.expires_at * 1000).toLocaleTimeString(locale())});
    expiry = setTimeout(() => {
      closePair();
      toast(t('ytCodeExpired'), true);
    }, Math.min(900000, Math.max(0, setup.expires_at * 1000 - Date.now())));
    pair.showModal();
  }

  async function copy(input) {
    const field = $(input), status = $('#yt-copy-feedback');
    if (!pair.open || !field.value) return;
    try {
      await copyText(field.value);
      status.classList.remove('modal-error');
      status.textContent = t(input === '#yt-command' ? 'tunnelInstallerCopied':'ytCopied');
    } catch {
      field.select();
      status.classList.add('modal-error');
      status.textContent = t('clipboardUnavailable');
    }
  }

  async function mutate(action, name, revision = model.revision) {
    if (!visible() || stale || failure || busy) return;
    const serial = ++epoch;
    busy = true;
    updateButtons();
    const addButton = $('#yt-create [type=submit]');
    if (create.open) addButton.disabled = $('#yt-create-cancel').disabled = true;
    try {
      const response = await api('/api/youtube', 'POST', {...action, revision});
      const {pairing, ...data} = response;
      if (serial !== epoch || !visible()) return;
      const id = action.op === 'add' ? data.exits.find(exit => exit.endpoint === action.endpoint)?.id : action.id;
      present(data, id, true);
      if (create.open) create.close();
      if (pairing) openPair(name || byId()?.name, pairing);
      if (action.op === 'save' && !action.enabled) toast(t('ytSaved'));
    } catch (error) {
      if (serial !== epoch) return;
      if (error.status === 409) {
        stale = true;
        if (create.open) create.close();
      } else if (create.open) {
        $('#yt-create-error').textContent = error.message;
        $('#yt-create-error').hidden = false;
      } else toast(error.message, true);
    } finally {
      busy = false;
      addButton.disabled = $('#yt-create-cancel').disabled = false;
      updateButtons();
    }
  }

  $('#yt-refresh').onclick = () => load(true);
  picker.onchange = () => {
    resetEditor();
    if (byId()) renderLinks(byId());
    updateButtons();
  };
  $('#yt-add').onclick = () => {
    $('#yt-create').reset();
    $('#yt-create-error').hidden = true;
    create.showModal();
  };
  $('#yt-create-cancel').onclick = () => closeModal(create);
  $('#yt-create').onsubmit = event => {
    event.preventDefault();
    void mutate({op:'add', name:$('#yt-name').value.trim(), endpoint:$('#yt-endpoint').value.trim(), port:Number($('#yt-port').value)});
  };
  search.oninput = accountList;
  $('#yt-user-list').onchange = event => {
    const box = event.target;
    if (box.checked) users.add(box.value);
    else users.delete(box.value);
    chosen();
    changed();
  };
  $('#yt-cancel').onclick = () => { resetEditor(); updateButtons(); };
  editor.onsubmit = async event => {
    event.preventDefault();
    const exit = byId(), revision = model.revision;
    if (!dirty || !exit || exit.enabled) return;
    const selection = selectedSources();
    const revoked = exit.sources.filter(src => src.paired &&
      !selection.some(row => row.id === src.id && row.endpoint === src.endpoint));
    if (revoked.length && !await askAction({title:'ytSave', message:t('ytPairLoss') + ' ' + revoked.map(title).join(', '),
      confirmLabel:'ytSave', danger:true})) return;
    void mutate({op:'save', id:exit.id, enabled:false, users:[...users], sources:selection}, null, revision);
  };
  tested.onchange = updateButtons;
  $('#yt-toggle').onclick = async () => {
    const exit = byId(), revision = model.revision, enabled = !exit.enabled;
    const changes = {op:'save', id:exit.id, enabled, users:exit.users, sources:exit.sources.map(({id,endpoint}) => ({id,endpoint}))};
    if (enabled) {
      if (exit.users.length > 1) {
        if (!tested.checked) return;
        changes.tested = true;
      }
      const hosts = exit.sources.map(title).join(', ');
      if (!await askAction({title:'ytStart', message:hosts + ' → ' + fill('ytStartHelp',{name:exit.name}) + ' ' +
          exit.users.join(', '),confirmLabel:'ytStart'})) return;
    }
    void mutate(changes, null, revision);
  };
  $('#yt-links').onclick = async event => {
    const button = event.target.closest('button[data-pair]');
    if (!button || button.disabled) return;
    const exit = byId(), revision = model.revision, server = button.dataset.pair;
    if (button.dataset.upgrade) {
      const command = model.upgrade[button.dataset.upgrade];
      try { await copyText(command); toast(t('ytCopied')); }
      catch { await askAction({title:'aghUpgrade',message:t('aghUpgradeHint'),confirmLabel:'done',copy:command}); }
      return;
    }
    const host = server === 'exit' ? exit : exit.sources.find(item => item.id === server);
    const name = title(host) + ' · ' + host.endpoint;
    if (host.paired && !await askAction({title:'ytRePair',message:fill('ytRePairHelp',{server:name}),confirmLabel:'ytRePair'})) return;
    void mutate({op:'pair',id:exit.id,server}, name, revision);
  };
  pair.addEventListener('close', closePair);
  $('#yt-copy-command').onclick = () => copy('#yt-command');
  $('#yt-copy-code').onclick = () => copy('#yt-code');
  $('#yt-copy-uninstall').onclick = async () => {
    try { await copyText(model.remove_command); toast(t('ytCopied')); }
    catch { await askAction({title:'ytCopyRemove',message:t('ytUninstall'),confirmLabel:'done',copy:model.remove_command}); }
  };
  $('#yt-delete').onclick = async () => {
    const exit = byId(), revision = model.revision;
    if (!exit.enabled && await askAction({title:'ytRemove',message:fill('ytRemoveConfirm',{name:exit.name}),danger:true,confirmLabel:'ytRemove'})) {
      void mutate({op:'remove',id:exit.id}, null, revision);
    }
  };

  function translate() {
    if (byId()) {
      const previous = new Map(sources().map(([box,input]) => [box.value,{checked:box.checked,value:input.value}]));
      sourceList(byId(),previous);
      accountList();
      renderLinks(byId(), Boolean(failure || stale));
    }
    updateButtons();
  }
  function leave() {
    epoch++;
    closePair();
    if (create.open) create.close();
    if (byId()) resetEditor();
    stale = false;
  }
  panel.addEventListener('toggle', () => { if (panel.open) void load(); else leave(); });
  window.addEventListener('pagehide', closePair);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) void load(); });
  setInterval(() => { if (visible()) void load(); }, 6000);
  return {load, leave, translate};
})();

const viewTitles = { overview:'overview', customers:'customers', nodes:'nodesTitle', settings:'settings', logs:'activity' };
function showView(name, updateHash = true) {
  if (!Object.hasOwn(viewTitles, name)) name = 'customers';
  if (document.body.dataset.view === 'settings' && name !== 'settings') {
    ytPanel.leave();
    clearBackupSecrets();
    deviceMeasurement?.abort('stopped');
  }

  document.body.dataset.view = name;
  if (name === 'settings') void ytPanel.load();
  $('#view-title').textContent = t(viewTitles[name]);
  document.querySelectorAll('.nav-link').forEach((link) => link.classList.toggle('active', link.hash === `#${name}`));
  if (['customers','overview'].includes(name) && cachedState && customerRefreshSeconds) void runCustomerRefresh(false);
  if (name === 'nodes') void loadNodes();
  if (name === 'settings') {
    void loadDiagnosticTargets();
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
  $('#add-form-wrap').classList.toggle('hidden');
  if (!$('#add-form-wrap').classList.contains('hidden')) {
    renderNewTunnel(true);
    $('#customers').scrollIntoView({block:'start',behavior:'auto'});
    $('#add-form input[name="username"]').focus();
  }
};
$('#cancel-add').onclick = () => $('#add-form-wrap').classList.add('hidden');
$('#new-expiry-mode').onchange = () => setExpiryInputs($('#new-expiry-mode'), $('#new-days-wrap'), $('#new-date-wrap'), $('#add-form [name="days"]'), $('#add-form [name="expiry_date"]'));
$('#generate-password').onclick = () => {
  const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%';
  const values = crypto.getRandomValues(new Uint8Array(24));
  $('#add-form input[name="password"]').value = Array.from(values, (value) => alphabet[value % alphabet.length]).join('');
};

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
  const canDismiss = () => !dialog.querySelector('[type="submit"]:disabled') && !dialog.classList.contains('is-closing');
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
  if (Number.isInteger(detail?.dtls) && Number.isInteger(detail?.tls)) items.push('DTLS ' + detail.dtls + ' · TLS ' + detail.tls);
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
$('#presence-list').addEventListener('click', event => {
  const control = event.target.closest('[data-probe-user]');
  if (!control || qualityDialog.open || presenceView?.mode !== 'online') return;
  const username = control.dataset.probeUser;
  const gateway = control.closest('[data-server]').dataset.server;
  const server = presenceView.report?.servers.find(row => row.id === gateway);
  const account = cachedState?.users.find(row => row.username === username);
  if (!account?.profile_token || !server?.available || !server.users[username]) return;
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
  setBusy($('#client-probe-start'),false);
  qualityDialog.showModal();
});
$('#client-probe-close').onclick = () => closeModal(qualityDialog);
qualityDialog.addEventListener('close', () => {
  qualitySelection = null;
  $('#client-probe-target').textContent = '';
  $('#client-probe-result').replaceChildren();
});
$('#client-probe-start').onclick = async function() {
  const selection = qualitySelection;
  if (!selection || this.disabled) return;
  const result = $('#client-probe-result');
  $('#client-probe-target span')?.remove();
  setBusy(this,true);
  result.textContent = t('qualityWait');
  try {
    const data = await api('/api/diagnostics/client','POST',selection);
    if (selection !== qualitySelection || !qualityDialog.open) return;
    if (!['ok','partial'].includes(data.status) || !data.samples?.length
        || !cachedState?.users.some(user => user.username === selection.username && user.profile_token === selection.expected_profile)) {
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
      const mtu = sample.mtu_ok === true ? t('testOk') : sample.mtu_ok === false ? t('qualityMtuMiss') : '—';
      rows.push(['MTU',sample.mtu + ' · ' + mtu,sample.mtu_ok === false]);
      result.insertAdjacentHTML('beforeend',qualityTable(rows));
      if (!sample.received) result.insertAdjacentHTML('beforeend','<p class="muted">' + escapeHtml(t('qualityNoReply')) + '</p>');
    }
  } catch {
    if (selection === qualitySelection) result.textContent = t('probeProblem');
  } finally {
    if (selection === qualitySelection) setBusy(this,false);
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

function presenceGroups(view) {
  const {mode,report} = view;
  const accounts = new Map((cachedState?.users || []).map(user => [user.username,user]));
  const live = new Map();
  const servers = (report?.servers || []).map(server => {
    const members = [];
    const title = server.kind === 'unknown' ? t('presenceUnknown')
      : server.kind === 'local' ? t('presenceLocal') : server.host || server.name;
    const caption = server.kind === 'node' ? (server.name !== server.host ? server.name : t('presenceNode'))
      : server.kind === 'local' ? server.host : '';
    if (server.available) {
      for (const [username,count] of Object.entries(server.users)) {
        const account = accounts.get(username);
        if (!account || !Number.isInteger(count) || count <= 0) continue;
        members.push({account,count,detail:server.details?.[username]});
        live.set(username,(live.get(username) || 0) + count);
      }
    }
    return {id:server.id, kind:server.kind, title, caption, available:server.available, members};
  });
  if (mode === 'online') return servers;
  const groups = new Map();
  for (const gateway of cachedState?.tunnel_policy?.gateways || []) {
    groups.set(gateway.id,{id:gateway.id, kind:'tunnel', title:gateway.domain, available:true, members:[]});
  }
  groups.set('general',{id:'general', kind:'general', title:t('presenceGeneral'), available:true, members:[]});
  for (const account of accounts.values()) {
    if (mode === 'active' ? customerAccountStatus(account) !== 'active' : !(account.profile_token || account.profile_url)) continue;
    const id = account.tunnel || 'general';
    if (!groups.has(id)) groups.set(id,{id,kind:'tunnel', title:account.tunnel_domain || id, available:true, members:[]});
    groups.get(id).members.push({account,count:live.get(account.username) || 0});
  }
  return [...groups.values()];
}

function renderPresence(reset = false) {
  const view = presenceView;
  if (!view) return;
  const {mode,report,failed,gateway} = view;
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
  note.hidden = !failed && report?.coverage_complete !== false;
  note.textContent = note.hidden ? '' : t(failed ? 'presenceError' : 'presencePartial');
  clock.textContent = report ? dateText(report.server_time,{timeStyle:'medium'}) : '';
  if (!report && (online || !cachedState)) {
    list.replaceChildren();
    view.markup = null;
    summary.textContent = failed ? t('presenceNoData') : t('loading');
    return;
  }
  const expanded = new Set([...list.querySelectorAll('details[open]')].map(el => el.dataset.server));
  const focused = document.activeElement?.closest('#presence-list .presence-group')?.dataset.server;
  const position = reset ? 0 : list.scrollTop;
  const names = new Set();
  let sessions = 0;
  let available = false;
  const groups = presenceGroups(view);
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
    const members = users.map(({account,count,detail}) => {
      const name = account.username;
      names.add(name);
      const assigned = online && account.tunnel && account.tunnel !== group.id;
      const mismatch = assigned ? `<small>${e(t('presenceSelected'))} · ${e(account.tunnel_domain || account.tunnel)}</small>` : '';
      const state = customerAccountStatus(account);
      const live = count ? 'true' : report?.coverage_complete ? 'false' : 'unknown';
      const status = count ? fill('sessionsCount',{count}) : state !== 'active' ? t(state)
        : live === 'false' ? t('offline') : '—';
      const info = qualityDetails(detail);
      const at = view.transports?.get(group.id + '/' + name)?.at;
      const change = online && at ? '<small class="check">' + e(t('qualityChanges')) + ' · ' + e(new Date(at).toLocaleTimeString(locale())) + '</small>' : '';
      const button = online && account.profile_token && ['local','tunnel'].includes(group.kind)
        ? '<button type="button" class="button ghost quality-open" data-probe-user="' + e(name) + '" aria-label="' + e(t('qualityOpen') + ' · ' + name) + '">' + e(t('qualityOpen')) + '</button>' : '';
      return `<div class="presence-user" data-username="${e(name)}" data-live="${live}"><b>${e(name)}${mismatch}${info ? '<small>' + e(info) + '</small>' : ''}${change}</b><span>${e(status)}</span>${button}</div>`;
    }).join('');
    const empty = !group.available ? 'presenceNoData' : online ? 'presenceNoOnline' : 'presenceEmpty';
    rows.push(`<details class="presence-group" data-server="${e(group.id)}" ${open ? 'open' : ''}>
      <summary>${customerActionIcon('tunnel')}<b>${e(group.title)}${details ? `<small>${e(details)}</small>` : ''}</b>
      <span class="presence-count${online && users.length ? ' live' : ''}">${count}</span></summary>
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
    let report;
    // A rename, reassignment or reused username can race two read-only requests.
    for (let attempt = 0; attempt < 2; attempt++) {
      if (!cachedState) await load();
      if (view !== presenceView) return;
      const [synced, sample] = await Promise.all([syncCustomers({force:true}), api('/api/server-presence')]);
      if (view !== presenceView) return;
      if (synced && sample.revision && sample.revision === cachedState?.tunnel_policy?.revision && Array.isArray(sample.servers)) {
        report = sample;
        break;
      }
    }
    trackTransports(view,report);
    view.report = report;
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
  if (customerRefreshSeconds) void refreshTelemetry();
});

function askAction({ title, message, confirmLabel = 'save', danger = false, field, copy }) {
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
  $('#action-message').textContent = message;
  submit.textContent = t(confirmLabel);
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
      input.value = copyBox.value = '';
      form.onsubmit = null;
      resolve(result);
    }, { once:true });
    dialog.showModal();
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
function renderClientHistory(user) {
  const box = $('#client-history-list');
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
  const current = `<strong class="client-section-title">${escapeHtml(t('currentDevices'))}</strong>` + (reported.length ? reported.map(device => `<article class="client-history-row"><strong>${escapeHtml(device.title)}</strong><small>${escapeHtml(device.rest)}</small></article>`).join('') : `<p class="muted">${escapeHtml(t('modelNotReported'))}</p>`);
  const history = records.length ? records.map(device => {
    const model = device.model || t('modelNotReported');
    const client = [device.platform,device.agent].filter(Boolean).join(' · ');
    const first = Number(device.first_seen) >= created ? device.first_seen : 0;
    return `<article class="client-history-row"><strong>${escapeHtml(model)}</strong><small>${escapeHtml(client)}</small><span>${escapeHtml(t('firstSeen'))}: ${escapeHtml(stamp(first))}</span><span>${escapeHtml(t('lastSeen'))}: ${escapeHtml(stamp(device.last_seen))}</span></article>`;
  }).join('') : `<p class="muted">${escapeHtml(t('noClientHistory'))}</p>`;
  box.innerHTML = current + hint + `<strong class="client-section-title">${escapeHtml(t('historyDevices'))}</strong>` + history;
}
let clientHistoryRequest = 0;
async function openClientHistory(username) {
  const user = cachedState?.users?.find(item => item.username === username);
  const dialog = $('#client-history-dialog');
  if (!user || dialog.open) return;
  const request = ++clientHistoryRequest;
  $('#client-history-title').textContent = fill('clientHistoryTitle',{ user:username });
  renderClientHistory(user); dialog.showModal();
  await refreshTelemetry();
  if (dialog.open && request === clientHistoryRequest) renderClientHistory(user);
}
function isNodeUpdateAvailable(current, latest) {
  if (!current || !latest) return false;
  const installed = current.split('.').map(Number);
  const target = latest.split('.').map(Number);
  const difference = target.findIndex((part, index) => part !== installed[index]);
  return difference !== -1 && target[difference] > installed[difference];
}

// The registered gateway ID is stable even when its published domain changes.
function managedTunnels(policy = cachedState?.tunnel_policy) {
  return (policy?.gateways || []).filter(gateway => gateway.managed);
}
function tunnelFilterOptions(select, groups) {
  const prior = select.value;
  select.replaceChildren(new Option(t('tunnelAll'), ''), new Option(t('tunnelReleased'), '*'),
    ...groups.map(g => new Option(g.domain, g.id)));
  if ([...select.options].some(option => option.value === prior)) select.value = prior;
}
function tunnelTargetOptions(select, policy, selected, general, creating = false) {
  const choices = general ? [new Option(t('tunnelReleased'), creating ? '*' : '')] : [];
  for (const gateway of creating ? policy.gateways : managedTunnels(policy)) {
    const ready = gateway.managed && gateway.ready && policy.hook_ready;
    const count = gateway.managed ? fill('tunnelCount', {count:gateway.count}) : t('tunnelNotManaged');
    const label = gateway.domain + ' · ' + count + (gateway.managed && !ready ? ' · ' + t('tunnel_unavailable') : '');
    const option = new Option(label, gateway.id);
    // During creation, a previously verified gateway can be selected to run a
    // fresh check. The form remains invalid until the server confirms readiness.
    option.disabled = !ready && !(creating && gateway.managed && gateway.recheck && policy.hook_ready);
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
function renderNewTunnel(reset = false) {
  const select = $('#new-tunnel');
  const open = !$('#add-form-wrap').classList.contains('hidden');
  const latest = cachedState?.tunnel_policy;
  if (!open || reset || (latest?.revision && latest.revision === newTunnelPolicy?.revision)) newTunnelPolicy = latest;
  const policy = newTunnelPolicy;
  const enabled = Boolean(policy?.gateways?.length);
  $('#new-tunnel-field').hidden = select.disabled = !enabled;
  if (!enabled) {
    select.setCustomValidity('');
    return select.replaceChildren();
  }
  const initial = managedTunnels(policy).length ? policy.default : '*';
  const selected = open && !reset && select.options.length ? select.value : initial;
  select.required = true;
  tunnelTargetOptions(select, policy, selected, !policy.default, true);
  renderNewTunnelIssue();
}
function renderNewTunnelIssue() {
  const select = $('#new-tunnel');
  const policy = newTunnelPolicy;
  const gateway = policy?.gateways?.find(row => row.id === select.value);
  const stale = policy?.revision !== cachedState?.tunnel_policy?.revision;
  const reason = stale ? 'tunnel_changed' : gateway && !policy.hook_ready ? 'tunnel_hook'
    : gateway && (!gateway.ready || !gateway.managed) ? probeLabels[gateway.error] || tunnelErrors[gateway.error] || 'tunnel_unavailable' : '';
  const issue = $('#new-tunnel-issue');
  issue.hidden = !reason;
  issue.textContent = reason ? t(reason) : '';
  select.setCustomValidity(issue.textContent);
  $('#new-tunnel-recheck').hidden = stale || !policy?.hook_ready || !gateway?.managed || gateway.ready || !gateway.recheck;
}
$('#new-tunnel').onchange = renderNewTunnelIssue;
$('#new-tunnel-recheck').onclick = async event => {
  const button = event.currentTarget;
  const gateway = $('#new-tunnel').value;
  const revision = newTunnelPolicy?.revision;
  if (button.disabled || button.hidden || !revision || revision !== cachedState?.tunnel_policy?.revision) return;
  setBusy(button, true);
  try {
    const policy = await api('/api/tunnel-recheck', 'POST', {gateway, revision});
    if (revision !== cachedState?.tunnel_policy?.revision || revision !== policy.revision) {
      throw new Error(t('tunnel_changed'));
    }
    // Invalidate any customer poll started before the check. Never resubmit the form.
    cachedState = {...cachedState, tunnel_policy:policy};
    renderTunnelAccess();
    if ($('#new-tunnel').value === gateway && !$('#add-form-wrap').classList.contains('hidden')) {
      const issue = $('#new-tunnel-issue').textContent;
      toast(issue || t('probeReady'), Boolean(issue));
    }
  } catch (error) { toast(error.message, true); }
  finally { setBusy(button, false); }
};
$('#manage-tunnels').onclick = event => {
  event.preventDefault();
  $('#add-form-wrap').classList.add('hidden');
  showView('nodes');
  $('#tunnel-access').scrollIntoView({block:'start'});
};
function renderTunnelAccess() {
  const policy = cachedState?.tunnel_policy;
  const groups = managedTunnels(policy);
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
  const parts = [t(label)];
  if (retry) parts.push(t('probeRetry'));
  return `<div class="gateway-probe" data-level="${retry || metric.phase !== 'failed' ? 'retry' : 'error'}">${escapeHtml(parts.join(' · '))}</div>`;
}

function renderTunnelCards() {
  const policy = cachedState?.tunnel_policy;
  const list = $('#tunnel-access-list');
  $('#tunnel-access').hidden = !policy?.gateways?.length;
  $('#access-unavailable').hidden = Boolean(policy?.hook_ready);
  const bytes = value => Number.isFinite(value) ? trafficText(value) : '—';
  const stat = (title, value, gateway = '') => `<div><dt>${escapeHtml(t(title))}</dt><dd${title === 'tunnelOnlineCount' && value > 0 ? ' class="is-online"' : ''}>${gateway
    ? `<button type="button" class="gateway-online-link" data-presence-gateway="${escapeHtml(gateway)}" aria-label="${escapeHtml(t('onlineNow') + ' · ' + (policy.gateways.find(item => item.id === gateway)?.domain || gateway))}" aria-haspopup="dialog" aria-controls="presence-dialog">${Number.isFinite(value) ? value : '—'}<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m6 3 5 5-5 5"/></svg></button>`
    : Number.isFinite(value) ? value : '—'}</dd></div>`;
  const markup = (policy?.gateways || []).map(gateway => {
    const metric = tunnelMetrics.get(gateway.id);
    const [health, label] = gatewayHealth(gateway, metric);
    const disabled = !policy.hook_ready || (!gateway.managed && (!gateway.ready || health === 'down' || metric?.phase === 'failed'));
    const id = escapeHtml(gateway.id);
    return `<article class="access-card">
      <header><strong>${escapeHtml(gateway.domain)}</strong>
        <div class="gateway-scope">
          <small>${escapeHtml(t(gateway.managed ? 'tunnelRestricted' : 'tunnelReleased'))}</small>
          <span class="gateway-health" data-status="${health}">WireGuard · ${escapeHtml(t(label))}</span>
        </div>
        ${policy.default === gateway.id ? `<span class="gateway-default">${escapeHtml(t('tunnelDefault'))}</span>` : ''}
      </header>
      ${gatewayIssue(metric)}
      <dl class="gateway-stats">
        ${stat('tunnelAssignedCount',gateway.count)}
        ${stat('tunnelOnlineCount',metric?.online,gateway.id)}
        ${stat('tunnelSessionsCount',metric?.sessions)}
      </dl>
      <div class="gateway-totals">
        <details><summary>${escapeHtml(t('tunnelWgTotals'))}</summary><p>${escapeHtml(t('tunnelWgTotalsHelp'))}</p></details>
        <span><span>↓ ${bytes(metric?.rx)}</span><span>↑ ${bytes(metric?.tx)}</span></span>
      </div>
      <div class="gateway-controls">
        <button type="button" class="button ghost" data-tunnel-id="${id}" ${tunnelSaving || keyBusy ? 'disabled' : ''}>${escapeHtml(t('tunnelOptions'))}</button>
        <button type="button" class="button primary" data-access-id="${id}" ${disabled?'disabled':''}>${escapeHtml(t(gateway.managed?'tunnelMoveCustomers':'tunnelProtect'))}</button>
      </div>
    </article>`;
  }).join('');
  if (markup === previousCards) return;
  previousCards = markup;
  const expanded = new Set([...list.querySelectorAll('details[open]')].map(
    el => el.closest('article').querySelector('[data-tunnel-id]').dataset.tunnelId));
  const focus = list.contains(document.activeElement) && document.activeElement;
  const id = focus && focus.closest('article')?.querySelector('[data-tunnel-id]').dataset.tunnelId;
  list.innerHTML = markup;
  for (const button of list.querySelectorAll('[data-tunnel-id]')) {
    const article = button.closest('article');
    if (expanded.has(button.dataset.tunnelId)) article.querySelector('details').open = true;
    if (id === button.dataset.tunnelId) {
      article.querySelector(focus.matches('summary') ? 'summary' : focus.dataset.presenceGateway ? '[data-presence-gateway]' : focus.dataset.accessId ? '[data-access-id]' : '[data-tunnel-id]').focus({preventScroll:true});
    }
  }
}

async function loadTunnelMetrics() {
  try {
    const result = await api('/api/tunnel-metrics');
    tunnelMetrics = new Map((result.gateways || []).map(row => [row.id, row]));
  } catch {
    // The last sample cannot be presented as a live connection after a failed poll.
    tunnelMetrics.clear();
  }
  renderTunnelCards();
  if (tunnel?.domain) renderTunnelFeedback();
}

$('#tunnel-access-list').onclick = event => {
  const online = event.target.closest('button[data-presence-gateway]');
  if (online) return openPresence('online', online.dataset.presenceGateway);
  const settings = event.target.closest('button[data-tunnel-id]');
  if (settings) return void selectTunnel(settings.dataset.tunnelId);
  const button = event.target.closest('button[data-access-id]');
  if (button) openTunnelAccess(button.dataset.accessId);
};
$('#access-cancel').onclick = () => closeModal($('#access-dialog'));

function openTunnelAccess(gatewayId, username) {
  const dialog = $('#access-dialog');
  if (dialog.open) return;
  // Retain this snapshot for every write, including the original account identities.
  const policy = cachedState?.tunnel_policy;
  const users = cachedState?.users || [];
  const group = policy?.gateways?.find(g => g.id === gatewayId);
  const user = users.find(member => member.username === username);
  if (!policy?.revision || (!group && !user?.profile_token)) return toast(t('tunnel_changed'), true);
  const form = $('#access-form');
  const confirm = $('#access-confirm');
  const current = $('#access-default');
  const target = $('#access-target');
  const unlock = $('#access-disable');
  const submit = $('#access-submit');
  const error = $('#access-error');
  form.reset();
  error.hidden = true;
  $('#access-group').hidden = !group;
  $('#access-customer').hidden = Boolean(group);
  const notice = message => {
    $('#access-notice').textContent = message;
    $('#access-consent').hidden = !message;
    confirm.required = Boolean(message);
    confirm.checked = false;
  };
  const existing = users.filter(member => member.tunnel === gatewayId);
  const additions = new Set();
  if (group) {
    if (existing.length !== group.count || existing.some(member => !member.profile_token)) {
      return toast(t('tunnel_changed'), true);
    }
    $('#access-title').textContent = group.domain;
    current.checked = group.id === policy.default;
    current.disabled = !group.ready && !current.checked;
    const list = $('#access-members');
    const filter = $('#access-filter');
    const search = $('#access-search');
    filter.replaceChildren();
    tunnelFilterOptions(filter, managedTunnels(policy));
    const refresh = () => {
      const count = existing.length + additions.size;
      $('#access-count').textContent = fill('tunnelCount', {count});
      $('#access-preview').hidden = !additions.size;
      $('#access-clear').disabled = !additions.size;
      $('#access-preview-count').textContent = fill('tunnelPreview', {count:additions.size});
      $('#access-preview-list').textContent = Array.from(additions, member => member.username).join(', ');
      unlock.hidden = !group.managed || count > 0;
      const warnings = [];
      if (!group.managed) warnings.push(t('tunnelProtectWarning'));
      if (additions.size) {
        const sources = new Map();
        for (const member of additions) {
          const label = member.tunnel_domain || member.tunnel || t('tunnelReleased');
          sources.set(label,(sources.get(label) || 0) + 1);
        }
        warnings.push(t('tunnelTransfer'), ...Array.from(sources, ([source,n]) => `${source} → ${group.domain} · ${n}`));
      }
      notice(warnings.join('\n'));
    };
    const draw = () => {
      const query = search.value.trim().toLowerCase();
      const matches = [...existing,...users.filter(member => member.tunnel !== group.id)].filter(member =>
        (!filter.value || (member.tunnel || '*') === filter.value) && member.username.toLowerCase().includes(query));
      $('#access-empty').hidden = matches.length > 0;
      const available = matches.filter(member => member.tunnel !== group.id && member.profile_token && group.ready);
      $('#access-select').textContent = t('tunnelSelectShown') + ' · ' + available.length;
      $('#access-select').disabled = !available.length;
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
        input.checked = member.tunnel === group.id || additions.has(member);
        input.disabled = member.tunnel === group.id || !member.profile_token || !group.ready;
        input.onchange = () => {
          if (input.checked) additions.add(member); else additions.delete(member);
          refresh();
        };
        const text = document.createElement('span');
        text.textContent = member.username;
        const source = document.createElement('small');
        source.textContent = member.tunnel_domain || member.tunnel || t('tunnelReleased');
        text.append(source);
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
    search.oninput = filter.onchange = draw;
    refresh();
    draw();
  } else {
    $('#access-title').textContent = user.username;
    tunnelTargetOptions(target, policy, user.tunnel || '', true);
    target.onchange = () => {
      const from = user.tunnel_domain || user.tunnel || t('tunnelReleased');
      const to = target.selectedOptions[0]?.textContent || '';
      const intent = t(target.value ? 'tunnelTransfer' : 'tunnelReleaseWarning');
      notice(target.value === (user.tunnel || '') ? '' : `${intent}\n${from} → ${to}`);
    };
    target.onchange();
  }
  async function save(managed) {
    if (submit.disabled) return;
    const revision = policy.revision;
    const previousDefault = policy.default === group?.id ? '' : policy.default;
    const payload = group ? {
      gateway:group.id, managed, revision,
      default:managed && current.checked ? group.id : previousDefault,
      members:[...existing,...additions].map(member => ({username:member.username, expected_profile:member.profile_token})),
    } : {tunnel:target.value, expected_profile:user.profile_token, revision};
    const path = group ? '/api/tunnel-policy' : `/api/users/${encodeURIComponent(username)}/tunnel`;
    setBusy(submit, true);
    unlock.disabled = $('#access-cancel').disabled = true;
    error.hidden = true;
    try {
      const result = await api(path,'POST',payload);
      await closeModal(dialog);
      if (result?.sessions_pending === true) toast(t('tunnelSessionsPending'), true);
      else toast(t(group ? 'tunnelListSaved' : 'tunnelMoved'));
      await load();
      if (group) void loadNodes();
    } catch (failure) {
      error.textContent = failure.message;
      error.hidden = false;
    } finally {
      unlock.disabled = $('#access-cancel').disabled = false;
      setBusy(submit, false);
    }
  }
  unlock.onclick = async () => {
    if (!group?.managed || existing.length || additions.size) return;
    if (await askAction({title:'tunnelUnprotect',message:group.domain + ' · ' + t('tunnelOpenWarning'),danger:true})) await save(false);
  };
  form.onsubmit = event => {
    event.preventDefault();
    if (!group && target.value === (user.tunnel || '')) return void closeModal(dialog);
    void save(true);
  };
  dialog.addEventListener('close', () => {
    $('#access-members').replaceChildren();
    $('#access-select').onclick = $('#access-clear').onclick = null;
    $('#access-preview').open = false;
    form.onsubmit = target.onchange = unlock.onclick = $('#access-search').oninput = $('#access-filter').onchange = null;
  }, {once:true});
  dialog.showModal();
}

function renderNodes(reset = false) {
  if (!nodeRouting) return;
  const form = $('#node-route-form');
  const statusKeys = { ready:'nodeReady', pending:'nodePending', offline:'nodeOffline',
    certificate:'nodeCertificate', vpn:'nodeVpn', syncing:'nodeSyncing' };
  for (const [slot, placeholder] of [['active', 'nodeLocal'], ['standby', 'nodeNoStandby']]) {
    const select = form.elements[slot];
    const selected = reset || !select.options.length ? nodeRouting[slot] : select.value;
    const options = [new Option(t(placeholder), '')];
    if (!nodeRouting.local_route_blocked) options.unshift(new Option(t('tunnelLocal'), 'local'));
    for (const [id, endpoint] of Object.entries(nodeRouting.tunnels || {})) {
      options.push(new Option(`${t('tunnelTitle')} · ${endpoint.host}`, id));
    }
    for (const node of nodeRouting.nodes) {
      if (node.route_blocked) continue;
      const option = new Option(node.name === node.host ? node.name : `${node.name} · ${node.host}`, node.id);
      option.disabled = node.status !== 'ready' && nodeRouting[slot] !== node.id;
      options.push(option);
    }
    select.replaceChildren(...options);
    select.value = options.some(option => option.value === selected && !option.disabled) ? selected : nodeRouting[slot];
  }
  $('#promote-node').disabled = !availableStandby(nodeRouting.standby);
  const list = $('#node-list');
  list.innerHTML = nodeRouting.nodes.map(node => {
    const e = escapeHtml;
    const role = nodeRouting.active === node.id ? t('active') : nodeRouting.standby === node.id ? t('backup') : '';
    const certificate = node.certificate_expires ? dateText(node.certificate_expires, { dateStyle:'medium' }) : '—';
    const lastSeen = node.last_seen ? dateText(node.last_seen, { dateStyle:'medium', timeStyle:'short' }) : '—';
    const stats = node.telemetry;
    const ramPercent = stats?.memory_used != null && stats.memory_total > 0 ? 100 * stats.memory_used / stats.memory_total : null;
    const percent = value => new Intl.NumberFormat(locale(), { style:'percent', maximumFractionDigits:1 }).format(value / 100);
    const keyLabel = node.can_recover_key ? 'nodeRecover' : node.has_key ? 'nodeReveal' : 'nodeKeyWaiting';
    const latest = updateInfo?.latest;
    const phase = node.update?.phase;
    const queued = phase === 'queued' || phase === 'running' || phase === 'verifying';
    const available = isNodeUpdateAvailable(node.version, latest);
    const connected = node.status !== 'pending' && node.status !== 'offline';
    const updateLabel = { queued:'nodeUpdateQueued', running:'nodeUpdateRunning', verifying:'nodeUpdateVerifying', installed:'nodeUpdateInstalled',
      failed:'nodeUpdateFailed', expired:'nodeUpdateExpired' }[phase];
    const releaseText = available ? fill('nodeUpdateAvailable', { version:latest })
      : t(latest ? 'nodeUpdateCurrent' : 'nodeUpdateNoRelease');
    return `<article class="node-card">
      <header class="node-card-head">
        <div class="node-identity">
          <span class="status-dot ${node.status === 'ready' ? 'online' : ''}"></span>
          <div><strong>${e(node.name)}</strong><p class="muted">${e(node.host)}:${e(node.port)}</p></div>
        </div>
        <div class="node-state">
          ${role ? `<span class="node-role">${e(role)}</span>` : ''}
          <strong class="node-status">${e(t(statusKeys[node.status] || 'unknown'))}</strong>
        </div>
      </header>
      ${node.usage_pending ? `<p class="notice warning node-usage-pending">${e(t('nodeUsagePending'))}</p>` : ''}
      ${stats ? `<dl class="node-metrics">
        <div><dt>${e(t('nodeTraffic'))}</dt><dd>${stats.traffic == null ? '—' : e(trafficText(stats.traffic))}</dd></div>
        <div><dt>${e(t('nodeRam'))}</dt><dd>${ramPercent == null ? '—' : e(percent(ramPercent))}</dd>
          ${ramPercent == null ? '' : `<small>${e(trafficText(stats.memory_used))} / ${e(trafficText(stats.memory_total))}</small>`}</div>
        <div><dt>${e(t('nodeCpu'))}</dt><dd>${stats.cpu == null ? '—' : e(percent(stats.cpu))}</dd></div>
        <div><dt>${e(t('nodeSessions'))}</dt><dd>${stats.sessions == null ? '—' : e(stats.sessions)}</dd></div>
      </dl>` : `<p class="muted node-metrics-note">${e(t(node.status === 'offline' ? 'nodeOffline' : node.status === 'pending' ? 'nodePending' : 'nodeMetricsWait'))}</p>`}
      ${node.version ? `<div class="node-update-row">
        <div><strong>${e(t('nodeVersion'))} v${e(node.version)}</strong>
          ${!connected || available || !updateLabel || phase === 'installed' ? `<small class="muted">${e(connected ? releaseText : t('nodeOffline'))}</small>` : ''}
          ${updateLabel ? `<span class="node-update-status" data-phase="${e(phase)}" role="status">${e(t(updateLabel))} · v${e(node.update.version)}</span>` : ''}
        </div>
        ${available ? `<button type="button" class="button ghost" data-node-update="${e(node.id)}" ${queued || !connected ? 'disabled' : ''}>${e(t('nodeUpdate'))}</button>` : ''}
      </div>` : connected ? `<p class="muted node-metrics-note">${e(t('nodeUpdateBootstrap'))}</p>` : ''}
      <div class="node-card-foot">
        <dl><div><dt>${e(t('nodeLastSeen'))}</dt><dd>${e(lastSeen)}</dd></div>
          <div><dt>${e(t('nodeCertExpiry'))}</dt><dd>${e(certificate)}</dd></div></dl>
        <div class="node-actions">
          <button type="button" class="button ghost node-eye" data-node-key="${e(node.id)}" title="${e(t(keyLabel))}" aria-label="${e(t(keyLabel))}" ${node.has_key || node.can_recover_key ? '' : 'disabled'}>
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6Z"/><circle cx="12" cy="12" r="2.5"/></svg>
          </button>
          <button type="button" class="button ghost" data-node-test="${e(node.id)}">${e(t('nodeTest'))}</button>
          ${nodeRouting.active === node.id ? '' : `<button type="button" class="button danger" data-remove-node="${e(node.id)}">${e(t('delete'))}</button>`}
        </div>
      </div>
    </article>`;
  }).join('') || `<p class="muted node-empty">${escapeHtml(t('nodeEmpty'))}</p>`;
}

let tunnel = null;
let tunnelSaving = false;
let tunnelWatched = null;
const tunnelWatchedRemovals = new Set();
let tunnelGateway = null;
let tunnelGateways = [];
let tunnelRequest = null;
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
  const title = retrying ? 'probeRetry' : probe ? probe : offline && phase === 'unconfirmed' ? (metric?.wireguard === false ? 'tunnelWgDown' : 'tunnelSyncOff')
    : tunnel?.removing && failed ? 'tunnelRemoveFailed' : tunnel?.removing && pending ? 'tunnelRemoving'
    : { saving:'tunnelSaving', queued:'tunnelQueued', gateway:'tunnelGatewayCheck', public:'tunnelPublicCheck', certificate:'tunnelCertificatePending',
    complete:route?.target ? 'tunnelDone' : 'tunnelOffDone', failed:'tunnelFailed', unconfirmed:'tunnelUnconfirmed',
    idle:!tunnel ? 'loading' : !tunnel.domain ? 'tunnelNotConfigured' : tunnel.connected ? 'tunnelReady' : 'tunnelWaiting' }[phase];
  const detail = tunnelError || (tunnel?.error && phase === 'failed'
    ? (retrying ? t(probe || 'probeNetwork') + ' · ' + t('probePaused')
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
  badge.textContent = t(failed || tunnel?.removing ? title : pending || tunnelSaving ? 'tunnelTesting' : route?.target ? 'active' : 'tunnelDirectNow');
  $('#tunnel-endpoints').hidden = !tunnel?.domain;
  const live = tunnel?.applied?.domain || tunnel?.domain || '';
  const domainPending = tunnel?.mode === 'automatic' && live && desired?.domain && desired.domain !== live;
  $('#tunnel-domain').textContent = domainPending ? `${live} → ${desired.domain}` : live;
  const change = $('#tunnel-change-domain');
  change.hidden = tunnel?.mode !== 'automatic' || !tunnel?.applied?.target || Boolean(tunnel?.removing);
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

function renderTunnel() {
  renderTunnelFeedback();
  const busy = tunnelSaving || keyBusy;
  $('#add-tunnel').disabled = busy;
  $('#cancel-tunnel-enroll').disabled = busy;
  for (const button of document.querySelectorAll('[data-tunnel-id]')) button.disabled = busy;
  $('#tunnel-summary-title').textContent = t(tunnelGateway === '' && $('#tunnel-settings').open ? 'tunnelAdd' : 'tunnelOptions');
  $('#tunnel-route').hidden = !tunnel?.domain;
  $('#tunnel-enroll').hidden = !tunnel || !!tunnel.domain;
  const gatewayPicker = $('#tunnel-gateway');
  $('#tunnel-gateway-picker').hidden = !tunnelGateways.length || tunnelGateway === '';
  const choices = tunnelGateways.map(({domain, published, removing}) =>
    [domain, removing ? `${published || domain} · ${t('tunnelRemovalLabel')}` : published || domain]);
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
  const managed = selectedPrivate();
  $('#gateway-install-help').hidden = Boolean(tunnel.applied || tunnel.removing);
  $('#tunnel-locked').hidden = !managed;
  $('#tunnel-removal').hidden = managed;
  if (managed) $('#tunnel-removal').open = false;
  const target = form.elements.target;
  const initial = form.dataset.gateway !== tunnel.domain;
  form.dataset.gateway = tunnel.domain;
  const selected = initial ? tunnel.desired?.target || '' : target.value;
  const options = [['', t('tunnelDirect')], ['local', t('tunnelLocal')]];
  for (const node of nodeRouting?.nodes || []) options.push([node.id, node.name]);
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
  const path = gateway === null ? '/api/tunnel' : `/api/tunnel?gateway=${encodeURIComponent(gateway)}`;
  tunnelRequest = api(path);
  try {
    const result = await tunnelRequest;
    if (!tunnelSaving && gateway === tunnelGateway) {
      if (gateway !== null && result.domain && result.domain !== gateway) throw new Error(t('tunnel_changed'));
      const previous = tunnel;
      tunnel = result;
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
    if (gateway === tunnelGateway && (manual || !tunnel)) { tunnelError = error.message || t('tunnelLoadingError'); renderTunnel(); }
  } finally {
    tunnelRequest = null;
    if (manual) setBusy(button, false);
  }
}

async function showTunnelKey(key) {
  try { await copyText(key); toast(t('tunnelCopied')); }
  catch { await askAction({title:'nodeReveal', message:t('tunnelKeyHint'), confirmLabel:'done', copy:key}); }
}

let previousGateway = null;
async function selectTunnel(gateway) {
  if (tunnelSaving || keyBusy) return;
  const settings = $('#tunnel-settings');
  if (gateway === '' && tunnelGateway !== '') {
    previousGateway = tunnelGateway;
    $('#tunnel-enroll').reset();
  }
  tunnelGateway = gateway;
  tunnelWatched = null;
  tunnel = null;
  tunnelError = '';
  $('#tunnel-removal').open = false;
  delete $('#tunnel-route').dataset.gateway;
  settings.open = true;
  renderTunnel();
  settings.scrollIntoView({block:'start'});
  if (tunnelRequest) await tunnelRequest.catch(() => {});
  if (gateway === tunnelGateway) await loadTunnel(true);
}

$('#add-tunnel').onclick = () => selectTunnel('');
$('#cancel-tunnel-enroll').onclick = () => {
  if (tunnelSaving || keyBusy) return;
  $('#tunnel-enroll').reset();
  $('#tunnel-settings').open = false;
  tunnelGateway = previousGateway;
  previousGateway = null;
  tunnel = null;
  tunnelError = '';
  renderTunnel();
  $('#add-tunnel').focus();
};
$('#tunnel-settings').addEventListener('toggle', () => {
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

async function copyTunnelInstaller(option, title) {
  const script = '/root/userrtm-install.sh';
  const command = `curl -fsSLo ${script} https://raw.githubusercontent.com/userrtm/userrtm-anyconnect-panel/main/install.sh && bash ${script} ${option}`;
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
    tunnelGateway = result.domain;
    previousGateway = null;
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
async function removeTunnel(force) {
  if (tunnelSaving || keyBusy || selectedPrivate() || !tunnel?.domain || (force ? !tunnel.can_force_remove : tunnel.removing)) return;
  const identity = tunnelIdentity();
  const gateway = identity.gateway;
  const title = force ? 'tunnelForceRemove' : 'tunnelRemoveTitle';
  const message = (tunnel.applied?.domain || gateway) + ' · ' + t(force ? 'tunnelForceConfirm' : 'tunnelRemoveConfirm');
  if (!await askAction({title, message, confirmLabel:force ? 'tunnelForceRemove' : 'delete', danger:true})) return;
  if (!stillSelected(identity) || selectedPrivate()) return toast(t('tunnel_changed'), true);
  tunnelSaving = true;
  tunnelWatched = null;
  tunnelError = '';
  renderTunnel();
  try {
    if (tunnelRequest) await tunnelRequest.catch(() => {});
    ({status:tunnel} = await api('/api/tunnel/remove','POST',{...identity,force}));
    if (tunnel.removing) {
      tunnelWatchedRemovals.add(gateway);
      toast(t('tunnelRemoving'));
    } else {
      tunnelWatchedRemovals.delete(gateway);
      toast(t('tunnelRemoved'));
    }
  } catch (error) { tunnelError = error.message; toast(error.message, true); }
  finally { tunnelSaving = false; renderTunnel(); }
  if (!tunnel?.domain) {
    await loadTunnel(true);
    void loadNodes();
    void load();
  }
}
$('#tunnel-change-domain').onclick = async () => {
  if (tunnelSaving || keyBusy || tunnel?.mode !== 'automatic' || !tunnel?.applied?.target || tunnel.removing) return;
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
setInterval(() => {
  if (!document.hidden && document.body.dataset.view === 'nodes') void loadTunnel();
}, 3000);

async function loadNodes() {
  if (nodeRequest || nodeMutation) return;
  if (document.body.dataset.view === 'nodes' && !presenceDialog.open) void syncCustomers();
  const button = $('#refresh-nodes');
  setBusy(button, true);
  const metrics = loadTunnelMetrics();
  nodeRequest = api('/api/nodes');
  try {
    const result = await nodeRequest;
    const fields = $('#node-route-form').elements;
    const savedSelection = nodeRouting && fields.active.value === nodeRouting.active && fields.standby.value === nodeRouting.standby;
    nodeRouting = result;
    renderNodes(savedSelection);
    await Promise.all([loadTunnel(), metrics]);
  }
  catch (error) { toast(error.message, true); }
  finally { nodeRequest = null; setBusy(button, false); }
}

async function updateNodes(button, action) {
  if (nodeMutation) return;
  nodeMutation = true;
  setBusy(button, true);
  try {
    if (nodeRequest) await nodeRequest.catch(() => {});
    await action();
  } catch (error) { toast(error.message, true); }
  finally { nodeMutation = false; setBusy(button, false); }
  await loadNodes();
}

async function saveNodeRouting(button, routing) {
  await updateNodes(button, async () => {
    nodeRouting = await api('/api/nodes/routing', 'POST', routing);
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
  return nodeRouting?.nodes.find(node => node.id === id && !node.route_blocked && node.status === 'ready');
}

$('#promote-node').onclick = async (event) => {
  const button = event.currentTarget;
  const standby = availableStandby(nodeRouting?.standby);
  if (standby && await askAction({ title:'nodeFailover', message:fill('nodeConfirmFailover', { name:standby.name }), confirmLabel:'nodeFailover' })) {
    const previous = availableStandby(nodeRouting.active);
    await saveNodeRouting(button, { active:standby.id, standby:previous?.id || '' });
  }
};
$('#node-add-form').onsubmit = async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  await updateNodes(event.submitter, async () => {
    await api('/api/nodes', 'POST', Object.fromEntries(new FormData(form)));
    form.reset();
    form.closest('details').open = false;
    toast(t('nodeSaved'));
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
$('#node-list').onclick = async (event) => {
  const update = event.target.closest('[data-node-update]');
  if (update) {
    const node = nodeRouting?.nodes.find(item => item.id === update.dataset.nodeUpdate);
    const version = updateInfo?.latest;
    if (!node || !isNodeUpdateAvailable(node.version, version)) return;
    if (!await askAction({ title:'nodeUpdate', message:fill('nodeUpdateConfirm', { name:node.name, version }), confirmLabel:'nodeUpdate' })) return;
    await updateNodes(update, async () => {
      const job = await api(`/api/nodes/${encodeURIComponent(node.id)}/update`, 'POST', { version });
      toast(t(job.phase === 'running' ? 'nodeUpdateRunning' : 'nodeUpdateQueued'));
    });
    return;
  }
  const test = event.target.closest('[data-node-test]');
  if (test) {
    selectedDiagnosticTarget = test.dataset.nodeTest;
    clearDiagnostics();
    showView('settings');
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
  const node = nodeRouting?.nodes.find(item => item.id === button.dataset.removeNode);
  if (!node || !await askAction({ title:'delete', message:fill('nodeConfirmRemove', { name:node.name }), confirmLabel:'delete', danger:true })) return;
  await updateNodes(button, async () => {
    await api(`/api/nodes/${encodeURIComponent(node.id)}`, 'DELETE');
    toast(t('nodeRemoved'));
  });
};
setInterval(() => { if (!document.hidden && document.body.dataset.view === 'nodes') void loadNodes(); }, 12000);

$('#add-form').onsubmit = async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const submit = form.querySelector('[type="submit"]');
  const formData = new FormData(form);
  const username = formData.get('username').trim();
  const password = formData.get('password');
  const mode = $('#new-expiry-mode').value;
  const max_same_clients = Number(formData.get('max_same_clients'));
  setBusy(submit, true);
  try {
    const expiry = expiryPayload(mode, formData.get('days'), formData.get('expiry_date'));
    const policy = newTunnelPolicy;
    const latest = cachedState?.tunnel_policy;
    if ((policy?.gateways?.length || latest?.gateways?.length) && policy?.revision !== latest?.revision) {
      throw new Error(t('tunnel_changed'));
    }
    const target = formData.get('tunnel');
    if (!$('#new-tunnel').disabled && $('#new-tunnel').validity.customError) throw new Error($('#new-tunnel').validationMessage);
    if ((managedTunnels(policy).length || policy?.default) && !target) throw new Error(t('tunnel_required'));
    const assignment = target === null ? {} : { tunnel:target === '*' ? '' : target, tunnel_revision:policy.revision };
    const result = await api('/api/users', 'POST', { username, password, ...expiry, max_same_clients, ...assignment });
    const credentials = fill('copyCredentials', { user:username, password, limit:max_same_clients, url:result.setup_url });
    let copied = true;
    try { await copyText(credentials); }
    catch { copied = false; }
    form.reset();
    $('#new-expiry-mode').value = 'days';
    $('#add-form [name="days"]').value = '30';
    setExpiryInputs($('#new-expiry-mode'), $('#new-days-wrap'), $('#new-date-wrap'), $('#add-form [name="days"]'), $('#add-form [name="expiry_date"]'));
    $('#add-form-wrap').classList.add('hidden');
    $('#customer-search').value = '';
    $('#customer-filter').value = 'all';
    $('#tunnel-filter').value = '';
    customerPage = 1;
    await load();
    const row = [...$('#users-body').querySelectorAll('.customer-detail')].find((item) => item.dataset.user === username);
    if (row) { row.classList.add('row-new'); row.scrollIntoView({ behavior:'smooth', block:'nearest' }); }
    toast(t(copied ? 'createdCopied' : 'customerAdded'));
    if (!copied) await askAction({ title:'credentialsTitle', message:t('clipboardUnavailable'), confirmLabel:'closeModal', copy:credentials });
  } catch (error) {
    toast(error.message, true);
    if (error.code === 'tunnel_unavailable') await syncCustomers({force:true});
  }
  finally { setBusy(submit, false); }
};

function openExpiryDialog(user, expiresAt, expectedProfile) {
  if ($('#expiry-dialog').open) return;
  expiryTarget = {user, expectedProfile};
  $('#expiry-error').hidden = true;
  $('#expiry-title').textContent = fill('expiryTitle', { user });
  $('#expiry-mode').value = expiresAt ? 'date' : 'unlimited';
  $('#expiry-days').value = '';
  if (expiresAt) {
    const d = new Date(expiresAt * 1000);
    const localDate = new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0,10);
    $('#expiry-date').value = localDate;
  } else $('#expiry-date').value = '';
  setExpiryInputs($('#expiry-mode'), $('#expiry-days-wrap'), $('#expiry-date-wrap'), $('#expiry-days'), $('#expiry-date'));
  $('#expiry-dialog').showModal();
}
$('#expiry-mode').onchange = () => setExpiryInputs($('#expiry-mode'), $('#expiry-days-wrap'), $('#expiry-date-wrap'), $('#expiry-days'), $('#expiry-date'));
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
    const payload = expiryPayload($('#expiry-mode').value, $('#expiry-days').value, $('#expiry-date').value);
    const {user, expectedProfile} = expiryTarget;
    await api(`/api/users/${encodeURIComponent(user)}/expiry`, 'POST', {...payload, expected_profile:expectedProfile});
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

function customerMenuGeometry(card, anchor, viewport, menuHeight) {
  const pad = 8;
  const minLeft = Math.max(card.left+pad, viewport.left+pad);
  const maxRight = Math.min(card.right-pad, viewport.right-pad);
  const width = Math.max(0, Math.min(244,maxRight-minLeft));
  const right = Math.max(minLeft+width,Math.min(anchor.right,maxRight));
  const left = right-width;
  const above = Math.max(0,anchor.top-viewport.top-pad);
  const below = Math.max(0,viewport.bottom-anchor.bottom-pad);
  const opensAbove = above >= menuHeight+pad || above >= below;
  const height = Math.max(0,Math.min(menuHeight,(opensAbove?above:below)-pad,viewport.height-2*pad));
  return {width,left:left-card.left,top:(opensAbove?anchor.top-pad-height:anchor.bottom+pad)-card.top,height,side:opensAbove?'above':'below'};
}
function positionCustomerMenu(menu, anchor) {
  const card = anchor.closest('.customer-expanded').getBoundingClientRect();
  const button = anchor.getBoundingClientRect();
  const visual = window.visualViewport;
  const left = visual?.offsetLeft || 0, top = visual?.offsetTop || 0;
  const width = visual?.width || document.documentElement.clientWidth;
  const height = visual?.height || window.innerHeight;
  const sticky = $('#customer-sticky').getBoundingClientRect();
  const topLimit = Math.max(top,Math.min(top+height,sticky.bottom));
  const viewport = {left,top:topLimit,width,height:Math.max(0,top+height-topLimit),right:left+width,bottom:top+height};
  menu.style.maxHeight = 'none';
  menu.style.width = customerMenuGeometry(card,button,viewport,0).width+'px';
  const geometry = customerMenuGeometry(card,button,viewport,menu.scrollHeight+2);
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
    $('#users-body').querySelectorAll('.customer-more-menu').forEach(node => { node.hidden = true; });
    $('#users-body').querySelectorAll('[data-menu-toggle]').forEach(node => node.setAttribute('aria-expanded', 'false'));
    if (menu) {
      menu.hidden = !open;
      menuToggle.setAttribute('aria-expanded', String(open));
      if (open) {
        // Mobile browsers can deliver a scroll event after the tap that opened
        // this menu. Close it only if the page actually moved since the tap.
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
  if (action !== 'account-switch') {
    if (menu) menu.hidden = true;
    openMenuButton?.setAttribute('aria-expanded', 'false');
  }
  const path = `/api/users/${encodeURIComponent(user)}`;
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
  if (action === 'clients') { void openClientHistory(user); return; }
  if (action === 'tunnel') { openTunnelAccess(null, user); return; }
  // Capture before the first dialog or await. A refresh can replace a
  // customer with a different account using the same username.
  const expectedProfile = cachedState?.users?.find(item => item.username === user)?.profile_token;
  if (typeof expectedProfile !== 'string' || !expectedProfile) return toast(t('deleteRefresh'), true);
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
  if (action === 'account-switch') {
    if (button.disabled) return;
    if (button.dataset.status === 'expired') {
      if (menu) menu.hidden = true;
      openMenuButton?.setAttribute('aria-expanded','false');
      openExpiryDialog(user, Number(button.dataset.expires) || null, expectedProfile);
      return;
    }
    const active = button.dataset.status !== 'active';
    button.disabled = true;
    button.setAttribute('aria-busy','true');
    try {
      await api(`${path}/status`, 'POST', {active, expected_profile:expectedProfile});
      // Change the switch only after the backend confirms the mutation.
      button.setAttribute('aria-checked',String(active));
      button.dataset.status = active ? 'active' : 'disabled';
      button.querySelector('small').textContent = t(active?'active':'accountPaused');
      const current = cachedState?.users?.find(item=>item.username===user && item.profile_token===expectedProfile);
      if (current) { current.status = active ? 'active' : 'disabled'; renderUsers(cachedState.users); }
      toast(t(active?'enabledToast':'disabledToast'));
      await load();
    } catch (error) { toast(error.message,true); }
    finally { button.disabled=false; button.removeAttribute('aria-busy'); }
    return;
  }
  try {
    if (action === 'limit') {
      const value = await askAction({ title:'deviceLimitAction', message:t('daysPrompt'),
        field:{ type:'number', value:button.dataset.limit || '1' } });
      if (value === null) return;
      const limit = Number(value);
      if (!Number.isInteger(limit) || limit < 1 || limit > 10) throw new Error(t('limitInvalid'));
      await api(`${path}/limit`, 'POST', { max_same_clients:limit, expected_profile:expectedProfile });
      toast(t('limitUpdated'));
    } else if (action === 'delete') {
      const message = `${fill('confirmDelete', { user })} ${t('deleteConsequences')}`;
      if (!await askAction({ title:'deleteAccount', message, confirmLabel:'delete', danger:true })) return;
      await api(path, 'DELETE', { expected_profile:expectedProfile });
      toast(t('customerDeleted'));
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
  if (event.target.closest('.customer-more-wrap')) return;
  $('#users-body')?.querySelectorAll('.customer-more-menu').forEach(menu => { menu.hidden = true; });
  $('#users-body')?.querySelectorAll('[data-menu-toggle]').forEach(button => button.setAttribute('aria-expanded', 'false'));
});

document.addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  const menu = $('#users-body')?.querySelector('.customer-more-menu:not([hidden])');
  if (!menu) return;
  menu.hidden = true;
  const button = menu.parentElement.querySelector('[data-menu-toggle]');
  button?.setAttribute('aria-expanded', 'false');
  button?.focus();
});
window.addEventListener('resize', () => {
  $('#users-body')?.querySelectorAll('.customer-more-menu:not([hidden])').forEach(menu => { menu.hidden = true; });
  $('#users-body')?.querySelectorAll('[data-menu-toggle]').forEach(button => button.setAttribute('aria-expanded', 'false'));
});
window.addEventListener('scroll', (event) => {
  if (event.target instanceof Element && event.target.closest('.customer-more-menu')) return;
  const menu = $('#users-body')?.querySelector('.customer-more-menu:not([hidden])');
  if (!menu || (event.target === document && Number(menu.dataset.openY) === window.scrollY)) return;
  menu.hidden = true;
  menu.parentElement.querySelector('[data-menu-toggle]')?.setAttribute('aria-expanded', 'false');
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
function clearBackupSecrets() {
  for (const id of [...backupFields, '#restore-passphrase']) $(id).value = '';
}
window.addEventListener('pagehide', clearBackupSecrets);
function backupReady() {
  const settings = cachedState?.settings?.telegram_backup;
  return Boolean(settings?.configured && settings.encryption_ready);
}
function setBackupBusy(button, busy) {
  backupBusy = busy;
  setBusy(button, busy);
  for (const id of backupButtons) $(id).disabled = busy;
  $('#send-backup-now').disabled = busy || !backupReady();
}
function renderBackupSettings(backup, refresh) {
  if (refresh) {
    $('#telegram-chat-id').value = backup.chat_id || '';
    $('#backup-interval').value = backup.interval_hours || 'off';
  }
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
$('#open-backup-settings').onclick = () => {
  showView('settings');
  $('#telegram-backups').open = true;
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
    if (warnings.length && !window.confirm(warnings.join('\n\n'))) return;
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
    renderBackupSettings(settings, true);
    $('#backup-status').textContent = t('backupSettingsSaved');
    toast(t('backupSettingsSaved'));
  } catch { toast(t('backupSaveFailed'), true); }
  finally { setBackupBusy(button, false); }
};
$('#send-backup-now').onclick = async (event) => {
  if (backupBusy || !backupReady()) return;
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
    await pollBackupJob('backup', result.backup_id);
  } catch { toast(t('backupFailed'), true); }
  finally { setBackupBusy(button, false); }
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
  if (!window.confirm(t('confirmBackupRestore'))) return;
  const button = event.currentTarget;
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

let cachedSnapshots = null;
function renderSnapshots(snapshots) {
  const box = $('#snapshot-list');
  const expanded = Boolean(box.querySelector('.history-more[open]'));
  box.innerHTML = snapshots.length ? compactHistory(snapshots.map(item => `<div class="snapshot-row"><span><strong>v${escapeHtml(item.version)}</strong><small>${escapeHtml(item.name)}</small></span><button type="button" class="button ghost rollback-button" data-snapshot="${escapeHtml(item.id)}">${escapeHtml(t('rollbackButton'))}</button></div>`), expanded) : `<p class="muted">${escapeHtml(t('noSnapshots'))}</p>`;
  $$('#snapshot-list .rollback-button').forEach(button => button.onclick = async () => {
      if (!window.confirm(t('confirmRollback'))) return;
      setBusy(button, true);
      try {
        await api('/api/versions/rollback', 'POST', { snapshot_id:button.dataset.snapshot });
        toast(t('rollbackStarted'));
        pollRollback();
      } catch (error) { toast(error.message, true); }
      finally { setBusy(button, false); }
  });
}
let snapshotsRequest = null;
async function loadSnapshots() {
  if (snapshotsRequest) return snapshotsRequest;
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
let rollbackPoll = null;
function pollRollback() {
  clearInterval(rollbackPoll);
  rollbackPoll = setInterval(async () => {
    try {
      const { status } = await api('/api/update/status');
      if (['rolled_back', 'failed'].includes(status.phase)) {
        clearInterval(rollbackPoll);
        if (status.phase === 'rolled_back') location.reload();
        else toast(status.error || t('rollbackFailed'), true);
      }
    } catch { clearInterval(rollbackPoll); }
  }, 2500);
}
$('#refresh-snapshots').onclick = loadSnapshots;
async function pollBackupJob(kind, id) {
  const restore = kind === 'restore';
  const display = $(restore ? '#restore-status' : '#backup-status');
  for (let attempt = 0; attempt < 120; attempt++) {
    await new Promise(resolve => setTimeout(resolve, 2500));
    try {
      const state = await api('/api/maintenance');
      const status = state[kind + '_status'];
      if (status?.id !== id) continue;  // Ignore a different worker's result.
      if (status.phase === 'failed') {
        const reason = { restore_rolled_back:'restoreRolledBack', rollback_failed:'restoreNeedsHelp',
          encryption_required:'backupKeyNeeded' }[status.error_code];
        display.textContent = t(reason || (restore ? 'backupRestoreFailed' : 'backupFailed'));
        toast(display.textContent, true);
        return;
      }
      if (status.phase === (restore ? 'restored' : 'sent')) {
        display.textContent = t(restore ? 'backupRestored' : 'backupSentToast');
        toast(display.textContent);
        if (restore) setTimeout(() => location.reload(), 1500);
        return;
      }
    } catch { /* The panel may be restarting. Wait for its own worker's result. */ }
  }
  display.textContent = t('backupStatusUnknown');
  toast(display.textContent, true);
}

$('#save-profile-settings').onclick = async (event) => {
  const button = event.currentTarget;
  const subscriptionBase = $('#subscription-base');
  if (!subscriptionBase.reportValidity()) return;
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
    const result = await api('/api/admin/password', 'POST', { current:formData.get('current'), new:formData.get('new') });
    toast(result.message);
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

function renderUpdate() {
  const running = requestingUpdate || updateJob?.phase === 'running';
  $('#refresh-customers').classList.toggle('panel-updating', running && updateConnection !== 'updateTimeout');
  const available = updateInfo?.available && !running;
  const banner = $('#update-banner');
  const install = $('#install-update');
  banner.classList.toggle('hidden', !available);
  banner.textContent = available ? fill('updateBanner', { version:updateInfo.latest }) : '';
  install.classList.toggle('hidden', !available);
  setBusy($('#check-update'), checkingRelease);
  $('#check-update').disabled = running || checkingRelease;
  let message = t('checkingUpdate');
  if (running) message = fill('installedVersion', { version:shownVersion });
  else if (checkingRelease) message = t('checkingUpdate');
  else if (available) message = fill('releaseInfo', { current:updateInfo.current, latest:updateInfo.latest });
  else if (updateInfo?.latest) message = fill('upToDate', { version:updateInfo.current });
  else if (updateInfo) message = fill('releaseUnavailable', { version:updateInfo.current || shownVersion });
  $('#update-details').textContent = message;
  $('#update-checked-at').textContent = updateInfo?.checked_at
    ? fill('checkedAt', { time:new Date(updateInfo.checked_at * 1000).toLocaleTimeString(locale()) }) : '';
  renderUpdateJob();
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
    if (!monitoringUpdate && !requestingUpdate && result.status) {
      updateJob = result.status;
      if (updateJob.phase === 'running') void watchUpdate();
    }
    if (manual && showResult) {
      const key = result.available ? 'releaseInfo' : result.latest ? 'upToDate' : 'releaseUnavailable';
      toast(fill(key, { current:result.current, latest:result.latest, version:result.current }), !result.latest);
    }
  } catch (failure) { error = failure.message; if (manual) toast(error, true); }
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
  showView('settings');
  $('#update-details').scrollIntoView({ block:'center', behavior:'smooth' });
};
$('#check-update').onclick = () => refreshUpdate(true);
$('#install-update').onclick = async () => {
  if (!updateInfo?.available || requestingUpdate || monitoringUpdate) return;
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

function renderDiagnostics() {
  renderGatewayTraffic();
  const note = $('#diagnostic-note');
  note.hidden = !diagnosticsReport || selectedDiagnosticTarget === 'local';
  note.textContent = t('testExternal');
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
  $('#diagnostic-list').innerHTML = fields.map(([key, title]) =>
    `<li><span>${escapeHtml(t(title))}${key === 'udp' && result.udp_port ? ' · ' + escapeHtml(result.udp_port) : ''}</span><b data-result="${result[key]}">${escapeHtml(t(result[key] === true ? 'testOk' : result[key] === false ? 'testFail' : 'unknown'))}</b></li>`
  ).join('');
  for (const [field, label] of [['reconnect_window', 'reconnectWindow'], ['ocserv_restarts', 'ocservRestarts']]) {
    if (result[field] !== undefined) $('#diagnostic-list').insertAdjacentHTML('beforeend', diagnosticRow(label, result[field]));
  }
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
  if (!window.confirm(t('confirmRepair'))) return;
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
document.addEventListener('visibilitychange', () => { if (!document.hidden && customerRefreshSeconds) void runCustomerRefresh(false); });
startCustomerRefresh();
setInterval(() => { if (cachedState && !document.hidden) paintCustomers(cachedState.users || []); }, 30000);
setInterval(() => { if (!document.hidden) void refreshUpdate(); }, 300000);

applyLanguage();
$('#refresh-customers').classList.add('panel-refreshing');
Promise.all([load({ waitForTelemetry:true }), new Promise(resolve => setTimeout(resolve, 750))])
  .finally(() => $('#refresh-customers').classList.remove('panel-refreshing'));
refreshUpdate();

